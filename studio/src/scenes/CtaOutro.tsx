import React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { BrandConfig, ReelScene, StyleOverride } from "../types";
import { SAFE_ZONE } from "../components/Backdrop";
import { Icon } from "../components/Icon";
import { resolveStyle, useEnter } from "../components/Motion";

export const CtaOutroScene: React.FC<{
  scene: ReelScene;
  brand: BrandConfig;
  globalStyle?: StyleOverride;
}> = ({ scene, brand, globalStyle }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const { palette } = brand;
  const st = resolveStyle(palette, globalStyle, scene.style);

  const cardIn = useEnter(3, 18, 125);
  const btnIn = useEnter(18, 16, 130);
  const arrowNudge = Math.sin((frame / fps) * 4.5) * 6;

  return (
    <AbsoluteFill
      style={{
        paddingTop: SAFE_ZONE.top + 80,
        paddingBottom: SAFE_ZONE.bottom,
        paddingLeft: SAFE_ZONE.left,
        paddingRight: SAFE_ZONE.right,
        display: "flex",
        flexDirection: "column",
        justifyContent: "center",
        alignItems: "center",
      }}
    >
      <div
        style={{
          width: "100%",
          padding: "70px 56px",
          borderRadius: Math.max(st.cardRadius, 24),
          background:
            "linear-gradient(155deg, rgba(23,32,41,0.94) 0%, rgba(14,19,24,0.96) 100%)",
          border: `2px solid ${palette.accent}`,
          boxShadow: `0 32px 80px rgba(0,0,0,0.52), 0 0 60px ${palette.accentSoft}`,
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          textAlign: "center",
          opacity: cardIn,
          transform: `scale(${interpolate(cardIn, [0, 1], [0.92, 1])}) translateY(${(1 - cardIn) * 28}px)`,
        }}
      >
        {/* Brand geometric mark */}
        <div
          style={{
            width: 108,
            height: 108,
            borderRadius: 30,
            background: palette.accentSoft,
            border: `2px solid ${palette.accent}`,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
            marginBottom: 34,
          }}
        >
          <Icon name={scene.icon || "handshake"} size={54} color={palette.accent} />
        </div>

        <div
          style={{
            fontFamily: "Space Grotesk, Inter, sans-serif",
            fontSize: 24,
            fontWeight: 700,
            letterSpacing: "0.24em",
            textTransform: "uppercase",
            color: palette.accent,
            marginBottom: 24,
          }}
        >
          {brand.name}
        </div>

        <h2
          style={{
            fontFamily: "Space Grotesk, Inter, sans-serif",
            fontSize: Math.round(70 * st.headlineScale),
            fontWeight: 700,
            lineHeight: 1.04,
            letterSpacing: "-0.03em",
            color: st.headlineColor,
            margin: 0,
            marginBottom: 26,
            textWrap: "balance",
          }}
        >
          {scene.headline}
        </h2>

        {scene.subheadline && (
          <p
            style={{
              fontFamily: "Inter, sans-serif",
              fontSize: Math.round(32 * st.bodyScale),
              lineHeight: 1.4,
              color: st.subheadlineColor,
              margin: 0,
              marginBottom: 48,
              maxWidth: 680,
              textWrap: "balance",
            }}
          >
            {scene.subheadline}
          </p>
        )}

        {/* CTA Pill */}
        <div
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: 18,
            padding: "28px 50px",
            borderRadius: 99,
            backgroundColor: palette.accent,
            color: "#11161C",
            fontFamily: "Space Grotesk, Inter, sans-serif",
            fontSize: 34,
            fontWeight: 700,
            boxShadow: `0 16px 40px ${palette.accentSoft}`,
            opacity: btnIn,
            transform: `scale(${interpolate(btnIn, [0, 1], [0.85, 1])})`,
            marginBottom: 34,
          }}
        >
          <span>{scene.ctaLabel || brand.default_cta_label || "Meer info"}</span>
          <span style={{ display: "inline-flex", transform: `translateX(${arrowNudge}px)` }}>
            <Icon name="arrow-right" size={32} color="#11161C" strokeWidth={2.8} />
          </span>
        </div>

        <div
          style={{
            fontFamily: "Inter, sans-serif",
            fontSize: 26,
            color: palette.textMuted,
            letterSpacing: "0.02em",
          }}
        >
          {scene.ctaSubtext || brand.cta_footer}
        </div>
      </div>
    </AbsoluteFill>
  );
};
