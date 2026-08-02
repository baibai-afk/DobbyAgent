let itemCounter = 0;

export function nextChatItemId(prefix: string): string {
  itemCounter += 1;
  return `${prefix}-${itemCounter}-${Date.now()}`;
}

/** @deprecated use nextChatItemId */
export const nextStreamItemId = nextChatItemId;
