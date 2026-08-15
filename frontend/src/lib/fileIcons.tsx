import type { LucideIcon } from "lucide-react";
import { Braces, File, FileCode, FileText, ScrollText } from "lucide-react";

const EXT_ICON: Record<string, LucideIcon> = {
  md: FileCode,
  mdx: FileCode,
  txt: FileText,
  log: ScrollText,
  json: Braces,
  yaml: Braces,
  yml: Braces,
  py: FileCode,
  ts: FileCode,
  tsx: FileCode,
  js: FileCode,
  jsx: FileCode,
  go: FileCode,
  rs: FileCode,
  java: FileCode,
  cpp: FileCode,
  c: FileCode,
  h: FileCode,
  css: FileCode,
  html: FileCode,
};

export function fileIconForName(name: string): LucideIcon {
  const dot = name.lastIndexOf(".");
  if (dot <= 0 || dot === name.length - 1) return File;
  const ext = name.slice(dot + 1).toLowerCase();
  return EXT_ICON[ext] ?? File;
}
