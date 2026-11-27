export type StreamPhase = "idle" | "streaming" | "paused" | "cancelling";

export type StreamState = {
  phase: StreamPhase;
  remoteRunning: boolean;
};

export type StreamAction =
  | { type: "START" }
  | { type: "PAUSE" }
  | { type: "CANCEL_START" }
  | { type: "CANCEL_DONE" }
  | { type: "STREAM_END"; remoteStillRunning?: boolean }
  | { type: "REMOTE_POLL_START" }
  | { type: "REMOTE_POLL_END" }
  | { type: "REMOTE_RUNNING" }
  | { type: "REMOTE_IDLE" };

export function initialStreamState(): StreamState {
  return { phase: "idle", remoteRunning: false };
}

export function streamReducer(state: StreamState, action: StreamAction): StreamState {
  switch (action.type) {
    case "START":
      return { phase: "streaming", remoteRunning: true };
    case "PAUSE":
      return { ...state, phase: "paused", remoteRunning: false };
    case "CANCEL_START":
      return { phase: "cancelling", remoteRunning: state.remoteRunning };
    case "CANCEL_DONE":
      return { phase: "idle", remoteRunning: false };
    case "STREAM_END":
      if (action.remoteStillRunning) {
        return { phase: "streaming", remoteRunning: true };
      }
      if (state.phase === "cancelling") {
        return { phase: "idle", remoteRunning: false };
      }
      return { phase: "idle", remoteRunning: false };
    case "REMOTE_POLL_START":
      return { phase: "streaming", remoteRunning: true };
    case "REMOTE_POLL_END":
      if (state.phase === "streaming" && !state.remoteRunning) {
        return { phase: "idle", remoteRunning: false };
      }
      return { ...state, remoteRunning: false, phase: state.phase === "paused" ? "paused" : "idle" };
    case "REMOTE_RUNNING":
      return { ...state, remoteRunning: true };
    case "REMOTE_IDLE":
      return { ...state, remoteRunning: false };
    default:
      return state;
  }
}

export function deriveStreamFlags(state: StreamState) {
  const { phase, remoteRunning } = state;
  return {
    phase,
    busy: phase === "streaming" || phase === "cancelling" || remoteRunning,
    canSend: phase === "idle" || phase === "paused",
    canStop: phase === "streaming" || remoteRunning,
    showPausedModal: phase === "paused",
    canCancel: phase === "streaming" || phase === "cancelling" || remoteRunning,
    stopDisabled: phase === "cancelling",
  };
}
