import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useVirtualizer } from "@tanstack/react-virtual";
import type { AgentEvent } from "../api/client";
import { SubagentSpawnCard } from "./SubagentSpawnCard";
import { ACTIVITY_LABEL_KEYS, deriveLiveActivity } from "../lib/chatActivity";
import { derivePlanDisplayFromItems } from "../lib/planProgress";
import { PlanProgressCard } from "./PlanProgressCard";
import { useI18n } from "../context/LocaleContext";
import type { ChatItem } from "../lib/chatTypes";
import { buildTimeline, shouldSkipAgentEvent, type TimelineRenderItem } from "./chat/timeline";
import {
  SCROLL_BOTTOM_THRESHOLD,
  agentDurationMs,
  buildAgentTimestamps,
  lastVisibleAgentItem,
  scrollToBottom,
  shouldShowActivityPulse,
  visibleStreamScrollKey,
} from "./chat/scroll";
import { AgentActivityGroup } from "./chat/AgentActivityGroup";
import { AgentNotice } from "./chat/AgentNotice";
import { StreamActivityRow, UserMessageBubble } from "./chat/ChatPrimitives";

export type { ChatItem } from "../lib/chatTypes";
export { deriveLiveActivity } from "../lib/chatActivity";
export { shouldSkipAgentEvent };
export { summarizeToolArguments } from "./chat/stepVisual";
export { ApprovalCard } from "./chat/ApprovalCard";

export function ChatMessageList({
  items,
  streamBusy = false,
  activityLabel,
  previewOpen = false,
  hidePlanProgress = false,
  planMode = false,
}: {
  items: ChatItem[];
  streamBusy?: boolean;
  activityLabel?: string;
  previewOpen?: boolean;
  hidePlanProgress?: boolean;
  planMode?: boolean;
}) {
  const { t } = useI18n();
  const { render, cards } = useMemo(() => buildTimeline(items, t), [items, t]);
  const [expandedIds, setExpandedIds] = useState<Set<string>>(() => new Set());
  const agentTimes = useMemo(() => buildAgentTimestamps(items), [items]);
  const scrollRef = useRef<HTMLDivElement>(null);
  const stickToBottomRef = useRef(true);
  const lastUserScrollKeyRef = useRef("");
  const prevScrollHeightRef = useRef(0);
  const [showNewMessages, setShowNewMessages] = useState(false);
  const visibleScrollKey = useMemo(() => visibleStreamScrollKey(items), [items]);

  const lastVisibleAgentId = useMemo(() => lastVisibleAgentItem(items)?.id ?? null, [items]);
  const agentDurations = useMemo(() => {
    const map = new Map<string, number>();
    for (const item of items) {
      if (item.kind !== "agent" || shouldSkipAgentEvent(item.event)) continue;
      const ms = agentDurationMs(item.id, items, agentTimes, streamBusy);
      if (ms !== undefined && ms > 0) map.set(item.id, ms);
    }
    return map;
  }, [items, agentTimes, streamBusy]);
  const showActivityPulse = useMemo(
    () => shouldShowActivityPulse(items, streamBusy),
    [items, streamBusy]
  );
  const pulseLabel =
    activityLabel ?? deriveLiveActivity(items, streamBusy, t) ?? t(ACTIVITY_LABEL_KEYS.default);

  const planProgress = useMemo(
    () => derivePlanDisplayFromItems(items, { currentTurnOnly: true, planMode }),
    [items, planMode]
  );

  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;

    const onScroll = () => {
      const distance = el.scrollHeight - el.scrollTop - el.clientHeight;
      const atBottom = distance < SCROLL_BOTTOM_THRESHOLD;
      stickToBottomRef.current = atBottom;
      if (atBottom) setShowNewMessages(false);
    };

    const onWheel = (e: WheelEvent) => {
      if (e.deltaY < 0) stickToBottomRef.current = false;
    };
    el.addEventListener("scroll", onScroll, { passive: true });
    el.addEventListener("wheel", onWheel, { passive: true });
    onScroll();
    return () => {
      el.removeEventListener("scroll", onScroll);
      el.removeEventListener("wheel", onWheel);
    };
  }, []);

  useEffect(() => {
    const userItems = items.filter((item) => item.kind === "user");
    const lastUser = userItems[userItems.length - 1];
    if (!lastUser) return;
    const scrollKey = `${userItems.length}:${lastUser.content}`;
    if (scrollKey === lastUserScrollKeyRef.current) return;
    lastUserScrollKeyRef.current = scrollKey;
    stickToBottomRef.current = true;
    setShowNewMessages(false);
    const el = scrollRef.current;
    if (el) scrollToBottom(el);
  }, [items]);

  useLayoutEffect(() => {
    const el = scrollRef.current;
    if (!el || !items.length) return;

    const prevHeight = prevScrollHeightRef.current;
    const wasAtBottom =
      prevHeight === 0 ||
      el.scrollTop + el.clientHeight >= prevHeight - SCROLL_BOTTOM_THRESHOLD;

    if (!wasAtBottom && prevHeight > 0) {
      prevScrollHeightRef.current = el.scrollHeight;
      if (streamBusy) setShowNewMessages(true);
      return;
    }

    if (stickToBottomRef.current || wasAtBottom) {
      setShowNewMessages(false);
      scrollToBottom(el, streamBusy ? "auto" : "smooth");
    }
    prevScrollHeightRef.current = el.scrollHeight;
  }, [visibleScrollKey, streamBusy, items.length]);

  const jumpToLatest = () => {
    const el = scrollRef.current;
    if (!el) return;
    stickToBottomRef.current = true;
    setShowNewMessages(false);
    scrollToBottom(el, "smooth");
  };

  const toggleExpanded = (id: string) => {
    setExpandedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const { virtualRender, tailRender, useVirtual } = useMemo(() => {
    let tailCount = 0;
    if (streamBusy && render.length) {
      let lastUserIdx = -1;
      for (let i = render.length - 1; i >= 0; i -= 1) {
        if (render[i].type === "user") {
          lastUserIdx = i;
          break;
        }
      }
      // Keep the whole current turn (your message + live agent output) in the live tail.
      tailCount = lastUserIdx >= 0 ? render.length - lastUserIdx : Math.min(2, render.length);
    }
    const vRender = render.slice(0, Math.max(0, render.length - tailCount));
    const tRender = render.slice(render.length - tailCount);
    return {
      virtualRender: vRender,
      tailRender: tRender,
      useVirtual: vRender.length > 12,
    };
  }, [render, streamBusy]);

  const virtualizer = useVirtualizer({
    count: virtualRender.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => 88,
    overscan: 10,
  });

  if (!items.length) return null;

  const renderTimelineNode = (node: TimelineRenderItem) => {
    if (node.type === "user") {
      return <UserMessageBubble key={node.id} content={node.content} />;
    }
    if (node.type === "subagent") {
      const card = cards.get(node.cardKey);
      if (!card) return null;
      return <SubagentSpawnCard key={`card-${node.cardKey}`} card={card} />;
    }
    if (node.type === "activity") {
      return (
        <AgentActivityGroup
          key={node.id}
          steps={node.steps}
          streaming={streamBusy && node.steps.some((step) => step.id === lastVisibleAgentId)}
          activeId={lastVisibleAgentId}
          expandedIds={expandedIds}
          onToggle={toggleExpanded}
          durations={agentDurations}
          t={t}
        />
      );
    }
    return <AgentNotice key={node.id} ev={node.event} t={t} />;
  };

  return (
    <div ref={scrollRef} className="relative flex-1 min-h-0 overflow-y-auto">
      <div className="chat-column">
      {planProgress && !hidePlanProgress && <PlanProgressCard plan={planProgress} t={t} />}
      {useVirtual ? (
        <div
          className="relative w-full"
          style={{ height: `${virtualizer.getTotalSize()}px` }}
        >
          {virtualizer.getVirtualItems().map((vRow) => {
            const node = virtualRender[vRow.index];
            const nodeKey =
              node.type === "subagent" ? `card-${node.cardKey}` : node.type === "user" ? node.id : node.id;
            return (
              <div
                key={nodeKey}
                ref={virtualizer.measureElement}
                data-index={vRow.index}
                className="absolute left-0 top-0 w-full pb-2"
                style={{ transform: `translateY(${vRow.start}px)` }}
              >
                {renderTimelineNode(node)}
              </div>
            );
          })}
        </div>
      ) : (
        virtualRender.map((node) => renderTimelineNode(node))
      )}
      {tailRender.map((node) => renderTimelineNode(node))}
      {showActivityPulse && <StreamActivityRow label={pulseLabel} />}
      {showNewMessages && (
        <div
          className={`sticky flex justify-center pointer-events-none z-10 ${
            previewOpen ? "bottom-24 right-4" : "bottom-24"
          }`}
        >
          <button
            type="button"
            onClick={jumpToLatest}
            className="pointer-events-auto px-3 py-1.5 rounded-pill bg-card text-xs text-foreground shadow-overlay-panel hover:bg-[var(--orion-hover-overlay)] transition-colors border-0"
          >
            {t("chat.newMessages")}
          </button>
        </div>
      )}
      </div>
    </div>
  );
}

/** @deprecated use ChatMessageList */
export function ChatStream({ events }: { events: AgentEvent[] }) {
  const items: ChatItem[] = events.map((event, i) => ({
    kind: "agent",
    id: `agent-${i}`,
    event,
    at: Date.now(),
  }));
  return <ChatMessageList items={items} />;
}
