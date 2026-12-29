import React from "react";
import {
  AbsoluteFill,
  Img,
  OffthreadVideo,
  interpolate,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { BackgroundMode, BrandPalette } from "../types";

const isVideoAsset = (src?: string) =>
  Boolean(src && /\.(mp4|mov|m4v|webm)(\?|$)/i.test(src));

export const SAFE_ZONE = {
  top: 190,
  bottom: 340,
  left: 72,
  right: 120,
};

export const Backdrop: React.FC<{
  mode: BackgroundMode;
  palette: BrandPalette;
  asset?: string;
  sceneIndex: number;
  scrimOpacity?: number;
}> = ({ mode, palette, asset, sceneIndex, scrimOpacity = 0.8 }) => {
  const frame = useCurrentFrame();
  const { durationInFrames, fps } = useVideoConfig();
  const t = frame / fps;

  // Subtle Ken Burns motion for photo backgrounds
  const scale = interpolate(frame, [0, durationInFrames], [1.04, 1.14], {
    extrapolateRight: "clamp",
  });
  const panX = interpolate(
    frame,
    [0, durationInFrames],
    sceneIndex % 2 === 0 ? [-14, 14] : [14, -14],
    { extrapolateRight: "clamp" }
  );
  const panY = interpolate(frame, [0, durationInFrames], [8, -10], {
    extrapolateRight: "clamp",
  });

  // Gentle grid drift
  const gridOffset = (t * 14) % 90;
  // Subtle ambient glow breathing
  const glowShiftX = 50 + Math.sin(t * 0.5 + sceneIndex) * 10;
  const glowShiftY = 28 + Math.cos(t * 0.4 + sceneIndex) * 8;

  const resolveSrc = (src: string) => {
    if (src.startsWith("http://") || src.startsWith("https://") || src.startsWith("data:")) {
      return src;
    }
    return staticFile(src.replace(/^\/+/, ""));
  };

  return (
    <AbsoluteFill style={{ backgroundColor: palette.bg, overflow: "hidden" }}>
      {(mode === "photo" || mode === "video") && asset ? (
        <>
          <AbsoluteFill
            style={{
              transform: `scale(${scale}) translate(${panX}px, ${panY}px)`,
              transformOrigin: "center center",
            }}
          >
            {mode === "video" || isVideoAsset(asset) ? (
              <OffthreadVideo
                src={resolveSrc(asset)}
                muted
                style={{
                  width: "100%",
                  height: "100%",
                  objectFit: "cover",
                  filter: "saturate(0.86) contrast(1.06)",
                }}
              />
            ) : (
              <Img
                src={resolveSrc(asset)}
                style={{
                  width: "100%",
                  height: "100%",
                  objectFit: "cover",
                  filter: "saturate(0.85) contrast(1.06)",
                }}
              />
            )}
          </AbsoluteFill>
          {/* Editorial dark slate scrim for ultra-crisp infographic legibility */}
          <AbsoluteFill
            style={{
              background: `linear-gradient(180deg, rgba(14,19,24,${Math.min(0.96, scrimOpacity + 0.02).toFixed(2)}) 0%, rgba(14,19,24,${Math.max(0.15, scrimOpacity - 0.08).toFixed(2)}) 45%, rgba(14,19,24,${Math.min(0.98, scrimOpacity + 0.1).toFixed(2)}) 100%)`,
            }}
          />
        </>
      ) : (
        <AbsoluteFill
          style={{
            background: `radial-gradient(circle at ${glowShiftX}% ${glowShiftY}%, ${palette.accentSoft} 0%, rgba(14,19,24,0) 58%), radial-gradient(circle at ${100 - glowShiftX}% 78%, ${palette.accent2Soft} 0%, rgba(14,19,24,0) 52%), ${palette.bg}`,
          }}
        />
      )}

      {/* Subtle architectural drafting grid */}
      <AbsoluteFill
        style={{
          backgroundImage: `linear-gradient(${palette.gridLine} 1px, transparent 1px), linear-gradient(90deg, ${palette.gridLine} 1px, transparent 1px)`,
          backgroundSize: "90px 90px",
          backgroundPosition: `${gridOffset}px ${gridOffset * 0.6}px`,
          opacity: mode === "photo" ? 0.55 : 1,
        }}
      />

      {/* Diagonal architectural beam accents */}
      {mode === "beams" && (
        <svg
          width="1080"
          height="1920"
          style={{ position: "absolute", inset: 0, opacity: 0.22 }}
        >
          <defs>
            <linearGradient id="beamGrad" x1="0" y1="0" x2="1" y2="1">
              <stop offset="0%" stopColor={palette.accent} stopOpacity="0.65" />
              <stop offset="100%" stopColor={palette.accent} stopOpacity="0" />
            </linearGradient>
          </defs>
          <polygon
            points={`${680 - t * 8},0 860,0 260,1920 80,1920`}
            fill="url(#beamGrad)"
            opacity="0.24"
          />
          <line
            x1="0"
            y1={420 + Math.sin(t * 0.6) * 20}
            x2="1080"
            y2={240 + Math.sin(t * 0.6) * 20}
            stroke={palette.border}
            strokeWidth="1.5"
          />
          <line
            x1="0"
            y1={1540 - Math.cos(t * 0.5) * 18}
            x2="1080"
            y2={1380 - Math.cos(t * 0.5) * 18}
            stroke={palette.border}
            strokeWidth="1.5"
          />
        </svg>
      )}

      {/* Subtle corner drafting registration ticks */}
      <svg
        width="1080"
        height="1920"
        style={{ position: "absolute", inset: 0, pointerEvents: "none", opacity: 0.35 }}
      >
        <path d="M56 172 H92 M56 172 V208" stroke={palette.accent} strokeWidth="2" fill="none" />
        <path d="M1024 172 H988 M1024 172 V208" stroke={palette.accent} strokeWidth="2" fill="none" />
        <path d="M56 1612 H92 M56 1612 V1576" stroke={palette.accent} strokeWidth="2" fill="none" />
        <path d="M1024 1612 H988 M1024 1612 V1576" stroke={palette.accent} strokeWidth="2" fill="none" />
      </svg>

      {/* Soft vignette */}
      <AbsoluteFill
        style={{
          background:
            "radial-gradient(ellipse at center, rgba(0,0,0,0) 48%, rgba(5,8,12,0.58) 100%)",
          pointerEvents: "none",
        }}
      />
    </AbsoluteFill>
  );
};
