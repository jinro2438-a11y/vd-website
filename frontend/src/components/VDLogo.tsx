import React from "react";

export const VDLogo: React.FC<{ className?: string }> = ({
  className = "w-14 h-10",
}) => {
  return (
    <div
      className={`relative flex items-center justify-center select-none ${className}`}
    >
      <svg
        viewBox="0 0 124 88"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        className="w-full h-full drop-shadow-[0_0_12px_rgba(226,232,240,0.65)] dark:drop-shadow-[0_0_14px_rgba(255,255,255,0.65)]"
      >
        <defs>
          {/* Main crystal silver-white body gradient */}
          <linearGradient id="vdCrystalBody" x1="10" y1="12" x2="112" y2="78" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#FFFFFF" stopOpacity="0.98" />
            <stop offset="32%" stopColor="#E2E8F0" stopOpacity="0.92" />
            <stop offset="60%" stopColor="#CBD5E1" stopOpacity="0.88" />
            <stop offset="85%" stopColor="#F8FAFC" stopOpacity="0.96" />
            <stop offset="100%" stopColor="#DBEAFE" stopOpacity="0.95" />
          </linearGradient>

          {/* Light-mode backing contrast gradient */}
          <linearGradient id="vdLightContrast" x1="10" y1="12" x2="112" y2="78" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#F8FAFC" />
            <stop offset="45%" stopColor="#CBD5E1" />
            <stop offset="75%" stopColor="#94A3B8" />
            <stop offset="100%" stopColor="#E2E8F0" />
          </linearGradient>

          {/* Faceted diagonal specular reflection */}
          <linearGradient id="vdFacetShine" x1="25" y1="10" x2="95" y2="75" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#FFFFFF" stopOpacity="0.9" />
            <stop offset="50%" stopColor="#FFFFFF" stopOpacity="0.12" />
            <stop offset="100%" stopColor="#FFFFFF" stopOpacity="0.7" />
          </linearGradient>

          {/* Outer luminous rim */}
          <linearGradient id="vdRimStroke" x1="8" y1="12" x2="116" y2="78" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#FFFFFF" />
            <stop offset="50%" stopColor="#E0F2FE" />
            <stop offset="100%" stopColor="#FFFFFF" />
          </linearGradient>

          <filter id="vdSoftGlow" x="-15%" y="-15%" width="130%" height="130%">
            <feDropShadow dx="0" dy="2" stdDeviation="2.5" floodColor="#1E293B" floodOpacity="0.35" />
          </filter>
        </defs>

        <g filter="url(#vdSoftGlow)">
          {/* Interlocked Slanted V */}
          <path
            d="M8 14 L23 14 L43.5 55.5 L64 14 L78.5 14 L49.5 72.5 C48.2 75 45.8 76 43.5 76 C41.2 76 38.8 75 37.5 72.5 L8 14 Z"
            className="fill-[url(#vdLightContrast)] dark:fill-[url(#vdCrystalBody)]"
            stroke="url(#vdRimStroke)"
            strokeWidth="1.6"
            strokeLinejoin="round"
          />

          {/* Interlocked Slanted D with angled inner notch matching reference */}
          <path
            d="M82.5 14 L92 14 C107.5 14 117 24.5 117 42.5 C117 62.5 104 75.5 84.5 75.5 L54 75.5 L68.5 47.5 L81.5 47.5 L73.5 62.5 L84 62.5 C95.5 62.5 102.5 54.5 102.5 42.5 C102.5 32.5 97 27 88 27 L76 27 L82.5 14 Z"
            className="fill-[url(#vdLightContrast)] dark:fill-[url(#vdCrystalBody)]"
            stroke="url(#vdRimStroke)"
            strokeWidth="1.6"
            strokeLinejoin="round"
          />

          {/* Subtle crystalline facet highlight overlay */}
          <path
            d="M11 15.5 L21.5 15.5 L43.5 58 L65.5 15.5 L76 15.5 L45 68 Z"
            fill="url(#vdFacetShine)"
            opacity="0.55"
          />
          <path
            d="M84 15.5 L92 15.5 C106 15.5 115 25 115 41.5 C109 32 100 25.5 89 25.5 L78.5 25.5 Z"
            fill="url(#vdFacetShine)"
            opacity="0.65"
          />
        </g>
      </svg>
    </div>
  );
};
