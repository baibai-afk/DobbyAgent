/// <reference types="vite/client" />

interface Window {
  orionDesktop?: {
    apiBase: string;
    pickFiles?: () => Promise<string[]>;
    pickFolder?: () => Promise<string | null>;
    openExternalUrl?: (url: string) => Promise<void>;
    openPath?: (absPath: string) => Promise<void>;
    showItemInFolder?: (absPath: string) => Promise<void>;
  };
}

declare namespace JSX {
  interface IntrinsicElements {
    webview: React.DetailedHTMLProps<
      React.HTMLAttributes<HTMLElement> & { src?: string; allowpopups?: string },
      HTMLElement
    >;
  }
}

