type OrionLogoProps = {
  size?: number;
  className?: string;
};

/** Orion Agent 品牌图标：带光环的星球 */
export function OrionLogo({ size = 32, className = "" }: OrionLogoProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 32 32"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      aria-hidden
    >
      <defs>
        <linearGradient id="orion-planet" x1="8" y1="6" x2="24" y2="26" gradientUnits="userSpaceOnUse">
          <stop stopColor="#34D399" />
          <stop offset="1" stopColor="#059669" />
        </linearGradient>
        <linearGradient id="orion-shine" x1="12" y1="10" x2="18" y2="16" gradientUnits="userSpaceOnUse">
          <stop stopColor="#FFFFFF" stopOpacity="0.45" />
          <stop offset="1" stopColor="#FFFFFF" stopOpacity="0" />
        </linearGradient>
      </defs>
      {/* 星点 */}
      <circle cx="26" cy="7" r="1" fill="#FBBF24" opacity="0.9" />
      <circle cx="6" cy="11" r="0.75" fill="#FDE68A" opacity="0.8" />
      <circle cx="27" cy="22" r="0.6" fill="#FDE68A" opacity="0.7" />
      {/* 轨道环 */}
      <ellipse cx="16" cy="17" rx="13" ry="4.5" stroke="#6EE7B7" strokeWidth="1.2" opacity="0.85" />
      {/* 星球 */}
      <circle cx="16" cy="16" r="9" fill="url(#orion-planet)" />
      <circle cx="16" cy="16" r="9" fill="url(#orion-shine)" />
      <path
        d="M11 18.5C12.8 20.2 15.2 20.5 17 19.2"
        stroke="#047857"
        strokeWidth="0.8"
        strokeLinecap="round"
        opacity="0.35"
      />
    </svg>
  );
}

/** 对话页空状态用的大号星球插画 */
export function OrionPlanetHero({ className = "" }: { className?: string }) {
  return (
    <svg
      width="140"
      height="140"
      viewBox="0 0 140 140"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={className}
      aria-hidden
    >
      <defs>
        <linearGradient id="hero-planet" x1="35" y1="30" x2="105" y2="110" gradientUnits="userSpaceOnUse">
          <stop stopColor="#6EE7B7" />
          <stop offset="0.5" stopColor="#10B981" />
          <stop offset="1" stopColor="#047857" />
        </linearGradient>
        <linearGradient id="hero-shine" x1="52" y1="48" x2="78" y2="72" gradientUnits="userSpaceOnUse">
          <stop stopColor="#FFFFFF" stopOpacity="0.5" />
          <stop offset="1" stopColor="#FFFFFF" stopOpacity="0" />
        </linearGradient>
        <radialGradient id="hero-glow" cx="0" cy="0" r="1" gradientUnits="userSpaceOnUse" gradientTransform="translate(70 72) rotate(90) scale(52)">
          <stop stopColor="#10B981" stopOpacity="0.18" />
          <stop offset="1" stopColor="#10B981" stopOpacity="0" />
        </radialGradient>
      </defs>
      <circle cx="70" cy="72" r="52" fill="url(#hero-glow)" />
      {/* 背景星点 */}
      <circle cx="28" cy="32" r="2" fill="#FBBF24" opacity="0.85" />
      <circle cx="112" cy="38" r="1.5" fill="#FDE68A" opacity="0.75" />
      <circle cx="18" cy="78" r="1.2" fill="#FDE68A" opacity="0.6" />
      <circle cx="118" cy="92" r="1.8" fill="#FBBF24" opacity="0.7" />
      <circle cx="92" cy="22" r="1" fill="#FFFFFF" opacity="0.5" />
      {/* 外环 */}
      <ellipse cx="70" cy="76" rx="58" ry="18" stroke="#34D399" strokeWidth="2" opacity="0.55" transform="rotate(-12 70 76)" />
      <ellipse cx="70" cy="76" rx="58" ry="18" stroke="#A7F3D0" strokeWidth="1" opacity="0.35" transform="rotate(-12 70 76)" />
      {/* 星球 */}
      <circle cx="70" cy="68" r="38" fill="url(#hero-planet)" />
      <circle cx="70" cy="68" r="38" fill="url(#hero-shine)" />
      <path
        d="M48 78C54 88 64 92 76 90C88 88 94 80 96 72"
        stroke="#065F46"
        strokeWidth="1.5"
        strokeLinecap="round"
        opacity="0.25"
      />
      <circle cx="58" cy="56" r="6" fill="#FFFFFF" fillOpacity="0.12" />
    </svg>
  );
}
