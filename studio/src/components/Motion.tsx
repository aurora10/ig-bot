import React from "react";
import { AbsoluteFill, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { BrandConfig, ReelScene, StyleOverride } from "../types";
import { SAFE_ZONE } from "./Backdrop";

export const resolveStyle = (
  palette: BrandConfig["palette"],
  globalStyle?: StyleOverride,
  sceneStyle?: StyleOverride
) => {
  const clamp = (v: number | undefined, lo: number, hi: number, fallback: number) =>
    typeof v === "number" && Number.isFinite(v) ? Math.max(lo, Math.min(hi, v)) : fallback;
  return {
    headlineColor: sceneStyle?.headlineColor || globalStyle?.headlineColor || palette.text,
    subheadlineColor: sceneStyle?.subheadlineColor || globalStyle?.subheadlineColor || palette.textMuted,
    accentColor: sceneStyle?.accentColor || globalStyle?.accentColor || palette.accent,
    headlineScale: clamp(sceneStyle?.headlineScale ?? globalStyle?.headlineScale, 0.7, 1.4, 1),
    bodyScale: clamp(sceneStyle?.bodyScale ?? globalStyle?.bodyScale, 0.75, 1.35, 1),
    scrimOpacity: clamp(sceneStyle?.scrimOpacity ?? globalStyle?.scrimOpacity, 0.2, 0.96, 0.8),
    cardRadius: clamp(sceneStyle?.cardRadius ?? globalStyle?.cardRadius, 8, 48, 30),
  };
};

export const useEnter = (delayFrames = 0, damping = 18, stiffness = 135) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  return spring({
    frame: Math.max(0, frame - delayFrames),
    fps,
    config: { damping, stiffness, mass: 0.85 },
  });
};

export const SceneFade: React.FC<{ children: React.ReactNode; isFirst?: boolean; isLast?: boolean }> = ({
  children,
  isFirst = false,
  isLast = false,
}) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  // Never start the opening frame at black/opacity 0 (players & IG use frame 0 as fallback thumbnail).
  const fadeIn = isFirst ? 1 : Math.min(1, frame / 8);
  const fadeOut = isLast ? 1 : Math.min(1, (durationInFrames - frame) / 9);
  const opacity = Math.max(0, Math.min(fadeIn, fadeOut));
  return <AbsoluteFill style={{ opacity }}>{children}</AbsoluteFill>;
};

export const StoryChrome: React.FC<{
  brand: BrandConfig;
  sceneIndex: number;
  totalScenes: number;
  sceneProgress: number; // 0..1 within current scene
}> = ({ brand, sceneIndex, totalScenes, sceneProgress }) => {
  const { palette } = brand;
  return (
    <div
      style={{
        position: "absolute",
        top: SAFE_ZONE.top - 56,
        left: SAFE_ZONE.left,
        right: SAFE_ZONE.right - 24,
        display: "flex",
        flexDirection: "column",
        gap: 18,
        zIndex: 20,
      }}
    >
      {/* Segmented progress indicator */}
      <div style={{ display: "flex", gap: 10 }}>
        {Array.from({ length: totalScenes }).map((_, i) => {
          const fill = i < sceneIndex ? 1 : i === sceneIndex ? sceneProgress : 0;
          return (
            <div
              key={i}
              style={{
                flex: 1,
                height: 5,
                borderRadius: 99,
                background: "rgba(244, 239, 230, 0.16)",
                overflow: "hidden",
              }}
            >
              <div
                style={{
                  width: `${Math.round(fill * 100)}%`,
                  height: "100%",
                  borderRadius: 99,
                  background: palette.accent,
                }}
              />
            </div>
          );
        })}
      </div>

      {/* Brand header row */}
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
          <div
            style={{
              width: 12,
              height: 12,
              borderRadius: 3,
              backgroundColor: palette.accent,
              transform: "rotate(45deg)",
            }}
          />
          <span
            style={{
              fontFamily: "Space Grotesk, Inter, sans-serif",
              fontSize: 22,
              fontWeight: 700,
              letterSpacing: "0.22em",
              color: palette.text,
            }}
          >
            {brand.name}
          </span>
        </div>

        <span
          style={{
            fontFamily: "Space Grotesk, Inter, sans-serif",
            fontSize: 20,
            fontWeight: 600,
            letterSpacing: "0.14em",
            color: palette.textMuted,
          }}
        >
          {String(sceneIndex + 1).padStart(2, "0")} / {String(totalScenes).padStart(2, "0")}
        </span>
      </div>
    </div>
  );
};

export const Eyebrow: React.FC<{
  text?: string;
  accent: string;
  delay?: number;
}> = ({ text, accent, delay = 0 }) => {
  const p = useEnter(delay);
  if (!text) return null;
  return (
    <div
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: 14,
        opacity: p,
        transform: `translateY(${(1 - p) * 18}px)`,
        marginBottom: 22,
      }}
    >
      <div
        style={{
          width: Math.round(38 * p),
          height: 3,
          borderRadius: 99,
          backgroundColor: accent,
        }}
      />
      <span
        style={{
          fontFamily: "Space Grotesk, Inter, sans-serif",
          fontSize: 24,
          fontWeight: 600,
          letterSpacing: "0.18em",
          textTransform: "uppercase",
          color: accent,
        }}
      >
        {text}
      </span>
    </div>
  );
};
