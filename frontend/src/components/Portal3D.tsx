import React, { useMemo, useState } from "react";
import { motion } from "framer-motion";
import { PLATFORMS, type PlatformMeta } from "../data/platforms";
import type { PlatformId } from "../types";
import { PlatformIcon } from "./PlatformIcon";

interface Portal3DProps {
  onSelectPlatform: (id: PlatformId) => void;
}

const EMBLEM_THEMES: Record<
  PlatformId,
  {
    orbBg: string;
    ringColor: string;
    haloShadow: string;
    labelSub: string;
  }
> = {
  youtube: {
    orbBg: "from-red-500 via-red-600 to-rose-700",
    ringColor: "border-red-400/50",
    haloShadow: "0 0 42px rgba(239, 68, 68, 0.5), 0 0 84px rgba(239, 68, 68, 0.22)",
    labelSub: "4K · Chapters · Subtitles",
  },
  tiktok: {
    orbBg: "from-cyan-400 via-slate-900 to-fuchsia-500",
    ringColor: "border-cyan-400/50",
    haloShadow: "0 0 42px rgba(34, 211, 238, 0.45), 0 0 80px rgba(217, 70, 239, 0.26)",
    labelSub: "Watermark-Free HD",
  },
  instagram: {
    orbBg: "from-amber-400 via-pink-500 to-purple-600",
    ringColor: "border-pink-400/50",
    haloShadow: "0 0 42px rgba(236, 72, 153, 0.45), 0 0 80px rgba(168, 85, 247, 0.25)",
    labelSub: "Reels · Posts · Audio",
  },
  facebook: {
    orbBg: "from-blue-400 via-blue-600 to-indigo-700",
    ringColor: "border-blue-400/50",
    haloShadow: "0 0 42px rgba(59, 130, 246, 0.5), 0 0 80px rgba(37, 99, 235, 0.25)",
    labelSub: "Watch · Reels · HD",
  },
  x: {
    orbBg: "from-slate-700 via-zinc-900 to-black",
    ringColor: "border-slate-300/45",
    haloShadow: "0 0 38px rgba(226, 232, 240, 0.3), 0 0 70px rgba(148, 163, 184, 0.16)",
    labelSub: "Videos · GIFs · Multi-Bitrate",
  },
  universal: {
    orbBg: "from-sky-400 via-indigo-500 to-violet-600",
    ringColor: "border-indigo-300/55",
    haloShadow: "0 0 45px rgba(99, 102, 241, 0.5), 0 0 90px rgba(56, 189, 248, 0.28)",
    labelSub: "Any Website · 1,000+ Sites",
  },
};

const FloatingPlanetEmblem: React.FC<{
  platform: PlatformMeta;
  index: number;
  onSelect: () => void;
}> = ({ platform, index, onSelect }) => {
  const theme = EMBLEM_THEMES[platform.id];
  const [tilt, setTilt] = useState({ rx: 0, ry: 0 });

  const handleMove = (e: React.MouseEvent<HTMLButtonElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const px = (e.clientX - r.left) / r.width - 0.5;
    const py = (e.clientY - r.top) / r.height - 0.5;
    setTilt({ rx: -py * 22, ry: px * 22 });
  };

  return (
    <motion.div
      initial={{ opacity: 0, y: 18, scale: 0.9 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      transition={{ duration: 0.5, delay: index * 0.06, ease: [0.22, 1, 0.36, 1] }}
      className="perspective-stage flex justify-center w-full"
    >
      <motion.button
        type="button"
        onClick={onSelect}
        onMouseMove={handleMove}
        onMouseLeave={() => setTilt({ rx: 0, ry: 0 })}
        animate={{ y: [0, index % 2 === 0 ? -7 : -5, 0] }}
        transition={{
          duration: 4.5 + (index % 3) * 0.8,
          repeat: Infinity,
          ease: "easeInOut",
        }}
        whileTap={{ scale: 0.93 }}
        style={{
          transform: `rotateX(${tilt.rx}deg) rotateY(${tilt.ry}deg)`,
        }}
        className="group relative flex flex-col items-center p-2 sm:p-3 rounded-[28px] w-full max-w-[200px] preserve-3d transition-transform duration-200 cursor-pointer focus:outline-none"
      >
        {/* Fluidly sized 3D sphere using clamp(vw, vh) so it never overflows small windows */}
        <div
          className="relative rounded-full flex items-center justify-center preserve-3d transition-transform duration-300 group-hover:scale-110"
          style={{
            width: "clamp(64px, min(14vw, 13.5vh), 112px)",
            height: "clamp(64px, min(14vw, 13.5vh), 112px)",
            boxShadow: theme.haloShadow,
          }}
        >
          <div
            className={`absolute -inset-2.5 rounded-full border border-dashed ${theme.ringColor} opacity-55 group-hover:opacity-100 transition duration-500`}
            style={{ transform: "rotateX(68deg) rotateY(-18deg)" }}
          />

          <div
            className={`w-full h-full rounded-full bg-gradient-to-br ${theme.orbBg} flex items-center justify-center text-white relative overflow-hidden border border-white/30 shadow-inner`}
            style={{ transform: "translateZ(18px)" }}
          >
            <div className="pointer-events-none absolute -top-5 -left-5 w-16 h-16 rounded-full bg-white/35 blur-md" />
            <div className="pointer-events-none absolute inset-0 bg-gradient-to-t from-black/30 via-transparent to-white/15" />

            <div className="relative z-10 drop-shadow-[0_4px_10px_rgba(0,0,0,0.45)] flex items-center justify-center w-[46%] h-[46%]">
              <PlatformIcon
                id={platform.id}
                className={
                  platform.id === "universal"
                    ? "w-full h-full animate-[spin_22s_linear_infinite]"
                    : "w-full h-full"
                }
              />
            </div>
          </div>
        </div>

        <div
          className="mt-2.5 sm:mt-3.5 text-center space-y-0.5"
          style={{ transform: "translateZ(24px)" }}
        >
          <div
            className="font-semibold tracking-tight text-slate-900 dark:text-white group-hover:text-blue-600 dark:group-hover:text-cyan-300 transition"
            style={{ fontSize: "clamp(13px, min(2vw, 2.2vh), 18px)" }}
          >
            {platform.id === "universal" ? "Any Website" : platform.name}
          </div>
          <div
            className="font-medium text-slate-500 dark:text-slate-400 hidden sm:block"
            style={{ fontSize: "clamp(10px, min(1.3vw, 1.45vh), 12px)" }}
          >
            {theme.labelSub}
          </div>
        </div>
      </motion.button>
    </motion.div>
  );
};

export const Portal3D: React.FC<Portal3DProps> = ({ onSelectPlatform }) => {
  const [stageTilt, setStageTilt] = useState({ rx: 0, ry: 0 });

  const stars = useMemo(
    () =>
      Array.from({ length: 42 }, (_, i) => ({
        id: i,
        left: `${(i * 37 + 11) % 98}%`,
        top: `${(i * 53 + 7) % 96}%`,
        size: (i % 3) + 1.5,
        dur: `${3 + (i % 4)}s`,
        delay: `${(i % 5) * 0.6}s`,
      })),
    []
  );

  const handleStageMove = (e: React.MouseEvent<HTMLElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const px = (e.clientX - rect.left) / rect.width - 0.5;
    const py = (e.clientY - rect.top) / rect.height - 0.5;
    setStageTilt({ rx: -py * 4, ry: px * 5 });
  };

  return (
    <section
      onMouseMove={handleStageMove}
      onMouseLeave={() => setStageTilt({ rx: 0, ry: 0 })}
      className="relative h-full w-full max-w-6xl mx-auto px-4 sm:px-6 flex flex-col items-center justify-evenly overflow-hidden select-none"
    >
      {/* Galaxy Starfield + Nebulae */}
      <div className="pointer-events-none fixed inset-0 -z-10 overflow-hidden">
        <div className="absolute -top-32 left-1/4 w-[520px] h-[520px] rounded-full bg-indigo-500/15 dark:bg-indigo-600/20 blur-[130px]" />
        <div className="absolute bottom-0 right-1/5 w-[480px] h-[480px] rounded-full bg-cyan-400/15 dark:bg-fuchsia-600/15 blur-[130px]" />
        <div className="absolute top-1/2 left-10 w-[320px] h-[320px] rounded-full bg-rose-400/10 dark:bg-red-500/10 blur-[110px]" />

        {stars.map((s) => (
          <span
            key={s.id}
            className="absolute rounded-full bg-slate-400/40 dark:bg-white/75 star-twinkle"
            style={{
              left: s.left,
              top: s.top,
              width: `${s.size}px`,
              height: `${s.size}px`,
              ["--twinkle-dur" as string]: s.dur,
              animationDelay: s.delay,
            }}
          />
        ))}
      </div>

      {/* Fluid Hero Title */}
      <motion.div
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.45 }}
        className="text-center max-w-2xl mx-auto shrink-0"
      >
        <h1
          className="font-semibold tracking-tight leading-[1.08] mb-2 bg-gradient-to-b from-slate-900 via-slate-800 to-slate-500 dark:from-white dark:via-slate-100 dark:to-slate-400 bg-clip-text text-transparent"
          style={{ fontSize: "clamp(26px, min(5.2vw, 5.5vh), 56px)" }}
        >
          Select Your Universe
        </h1>
        <p
          className="text-slate-600 dark:text-slate-400 leading-snug max-w-xl mx-auto"
          style={{ fontSize: "clamp(11px, min(1.8vw, 1.9vh), 15px)" }}
        >
          Tap any glowing 3D emblem to launch its dedicated download &amp;
          clipping studio, or explore the globe for any link on the web.
        </p>
      </motion.div>

      {/* Zero-scroll 3D Galaxy Grid */}
      <div className="perspective-stage w-full flex-1 flex items-center justify-center max-h-[68vh]">
        <div
          className="grid grid-cols-2 sm:grid-cols-3 gap-y-2 sm:gap-y-4 gap-x-3 sm:gap-x-8 items-center justify-items-center w-full transition-transform duration-300 ease-out preserve-3d"
          style={{
            transform: `rotateX(${stageTilt.rx}deg) rotateY(${stageTilt.ry}deg)`,
          }}
        >
          {PLATFORMS.map((platform, idx) => (
            <FloatingPlanetEmblem
              key={platform.id}
              platform={platform}
              index={idx}
              onSelect={() => onSelectPlatform(platform.id)}
            />
          ))}
        </div>
      </div>
    </section>
  );
};
