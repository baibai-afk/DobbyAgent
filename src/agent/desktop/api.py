from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from agent.branding import APP_NAME
from agent.config import get_settings
from agent.desktop.chat import (
    SessionBusyError,
    cancel_all_sessions,
    cancel_session,
    ensure_runtime_idle,
    get_or_create_runtime,
    prepare_runtime_for_turn,
    resume_session,
    stream_agent_events,
)
from agent.desktop.routes_goal import prepare_turn_goal, router as goal_router
from agent.desktop.routes_kb import router as kb_router
from agent.desktop.routes_memory import router as memory_router
from agent.desktop.routes_plugins import router as plugins_router
from agent.desktop.routes_schedule import router as schedule_router
from agent.desktop.routes_sessions import router as sessions_router
from agent.desktop.routes_runs import router as runs_router
from agent.desktop.routes_settings import router as settings_router
from agent.desktop.routes_skills import router as skills_router
from agent.desktop.routes_terminal import router as terminal_router
from agent.desktop.routes_workspace import router as workspace_router
from agent.desktop.schedule_daemon import (
    schedule_daemon_status,
    start_embedded_schedule_daemon,
    stop_embedded_schedule_daemon,
)
from agent.desktop.schemas import ChatCancelRequest, ChatResumeRequest, ChatStreamRequest


@asynccontextmanager
async def _desktop_lifespan(_app: FastAPI):
    start_embedded_schedule_daemon()
    try:
        yield
    finally:
        stop_embedded_schedule_daemon()


def create_app() -> FastAPI:
    app = FastAPI(title=f"{APP_NAME} Desktop", version="1.0.0", lifespan=_desktop_lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.api_route("/api/health", methods=["GET", "HEAD"])
    def health() -> dict[str, str]:
        return {
            "status": "ok",
            "app": APP_NAME,
            "schedule_daemon": schedule_daemon_status(),
        }

    @app.post("/api/chat/stream")
    async def chat_stream(body: ChatStreamRequest, request: Request) -> StreamingResponse:
        if not body.message.strip() and not body.resume:
            raise HTTPException(status_code=400, detail="message is required")
        try:
            runtime = get_or_create_runtime(
                session_id=body.session_id,
                model=body.model,
                prompt_profile=body.prompt_profile,
            )
            if not body.resume and runtime.memory.pending is not None:
                from agent.interaction import clear_pending

                clear_pending(runtime.memory)
                from agent.session_store import save_session

                save_session(runtime.memory, force=True)
            prepare_runtime_for_turn(runtime)
        except SessionBusyError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        goal = body.message.strip() or "continue"
        turn_goal_mode = bool(body.goal_mode and goal != "continue")
        turn_plan_mode = bool(body.plan_mode and goal != "continue")

        runtime.memory.client_context = body.client_context
        runtime.memory.client_locale = body.locale

        if body.goal_mode:
            from agent.goal.models import GoalState
            from agent.goal.commands import execute_goal_command
            from agent.goal.parser import GoalCommand
            from agent.goal.service import GoalTransitionError

            goal_obj = runtime.memory.session_goal
            if goal_obj is not None and goal_obj.state == GoalState.Paused:
                try:
                    execute_goal_command(runtime.memory, GoalCommand(action="resume"))
                    from agent.session_store import save_session

                    save_session(runtime.memory, force=True)
                except GoalTransitionError:
                    pass

        if turn_goal_mode:
            try:
                prepare_turn_goal(runtime.memory, goal)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            from agent.session_store import save_session

            save_session(runtime.memory, force=True)

        return StreamingResponse(
            stream_agent_events(
                goal=goal,
                runtime=runtime,
                resume=body.resume,
                goal_mode=turn_goal_mode,
                plan_mode=turn_plan_mode,
                disconnect=request.is_disconnected,
            ),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Session-Id": runtime.memory.session_id or "",
            },
        )

    @app.post("/api/chat/resume")
    async def chat_resume(body: ChatResumeRequest, request: Request) -> StreamingResponse:
        try:
            runtime, resume_stream = resume_session(
                session_id=body.session_id,
                approved=body.approved,
                answer=body.answer,
                trust_tool=body.trust_tool,
                trust_all_commands=body.trust_all_commands,
                extra_steps=body.extra_steps,
            )
            ensure_runtime_idle(runtime)
        except SessionBusyError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        if not resume_stream:
            async def stopped_stream():
                yield "event: done\ndata: {}\n\n"

            return StreamingResponse(
                stopped_stream(),
                media_type="text/event-stream",
                headers={
                    "Cache-Control": "no-cache",
                    "Connection": "keep-alive",
                    "X-Session-Id": runtime.memory.session_id or "",
                },
            )

        from agent.goal.models import GoalState

        goal = runtime.memory.session_goal
        resume_goal_mode = goal is not None and goal.state == GoalState.Active

        return StreamingResponse(
            stream_agent_events(
                goal="",
                runtime=runtime,
                resume=True,
                goal_mode=resume_goal_mode,
                disconnect=request.is_disconnected,
            ),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Session-Id": runtime.memory.session_id or "",
            },
        )

    @app.post("/api/chat/cancel")
    async def chat_cancel(body: ChatCancelRequest) -> dict[str, str]:
        try:
            cancel_session(session_id=body.session_id)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"status": "cancelled"}

    @app.post("/api/sessions/cancel-all")
    async def sessions_cancel_all() -> dict[str, int | str]:
        count = cancel_all_sessions()
        return {"status": "cancelled", "count": count}

    app.include_router(sessions_router)
    app.include_router(runs_router)
    app.include_router(goal_router)
    app.include_router(skills_router)
    app.include_router(memory_router)
    app.include_router(kb_router)
    app.include_router(schedule_router)
    app.include_router(plugins_router)
    app.include_router(settings_router)
    app.include_router(workspace_router)
    app.include_router(terminal_router)

    return app
