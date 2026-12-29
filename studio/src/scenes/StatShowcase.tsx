import React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { BrandConfig, ReelScene, StyleOverride } from "../types";
import { SAFE_ZONE } from "../components/Backdrop";
import { Icon } from "../components/Icon";
import { Eyebrow, resolveStyle, useEnter } from "../components/Motion";

export const StatShowcaseScene: React.FC<{
  scene: ReelScene;
  brand: BrandConfig;
  globalStyle?: StyleOverride;
}> = ({ scene, brand, globalStyle }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const { palette } = brand;
  const st = resolveStyle(palette, globalStyle, scene.style);

  const ringIn = useEnter(4, 20, 100);
  const headIn = useEnter(10, 18, 130);
  const cardsIn = useEnter(22, 18, 120);

  const radius = 210;
  const stroke = 20;
  const circumference = 2 * Math.PI * radius;
  const targetPct = Math.max(8, Math.min(100, scene.statProgress ?? 82));
  const animPct = interpolate(frame, [6, Math.round(fps * 1.4)], [0, targetPct], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const dashOffset = circumference * (1 - animPct / 100);

  const displayStat = (() => {
    if (typeof scene.statTarget === "number") {
      const val = interpolate(frame, [6, Math.round(fps * 1.25)], [0, scene.statTarget], {
        extrapolateLeft: "clamp",
        extrapolateRight: "clamp",
      });
      const rounded = Number.isInteger(scene.statTarget)
        ? Math.round(val).toString()
        : val.toFixed(1);
      return `${scene.statPrefix || ""}${rounded}${scene.statSuffix || ""}`;
    }
    return scene.statValue || "14d";
  })();

  const items = scene.items || [];

  return (
    <AbsoluteFill
      style={{
        paddingTop: SAFE_ZONE.top + 78,
        paddingBottom: SAFE_ZONE.bottom,
        paddingLeft: SAFE_ZONE.left,
        paddingRight: SAFE_ZONE.right,
        display: "flex",
        flexDirection: "column",
        justifyContent: "center",
        alignItems: "center",
        textAlign: "center",
      }}
    >
      <Eyebrow text={scene.eyebrow} accent={st.accentColor} delay={2} />

      <h2
        style={{
          fontFamily: "Space Grotesk, Inter, sans-serif",
          fontSize: Math.round(64 * st.headlineScale),
          fontWeight: 700,
          lineHeight: 1.06,
          letterSpacing: "-0.025em",
          color: st.headlineColor,
          margin: 0,
          marginBottom: 46,
          textWrap: "balance",
          opacity: headIn,
          transform: `translateY(${(1 - headIn) * 24}px)`,
        }}
      >
        {scene.headline}
      </h2>

      {/* Animated radial progress gauge */}
      <div
        style={{
          position: "relative",
          width: 480,
          height: 480,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          marginBottom: 44,
          transform: `scale(${interpolate(ringIn, [0, 1], [0.85, 1])})`,
          opacity: ringIn,
        }}
      >
        <svg width="480" height="480" style={{ transform: "rotate(-90deg)" }}>
          <defs>
            <linearGradient id="statRingGrad" x1="0%" y1="0%" x2="100%" y2="100%">
              <stop offset="0%" stopColor={palette.accent} />
              <stop offset="100%" stopColor={palette.accent2} />
            </linearGradient>
          </defs>
          <circle
            cx="240"
            cy="240"
            r={radius}
            stroke="rgba(244,239,230,0.10)"
            strokeWidth={stroke}
            fill="rgba(18,25,33,0.68)"
          />
          <circle
            cx="240"
            cy="240"
            r={radius}
            stroke="url(#statRingGrad)"
            strokeWidth={stroke}
            strokeLinecap="round"
            fill="none"
            strokeDasharray={circumference}
            strokeDashoffset={dashOffset}
          />
        </svg>

        <div
          style={{
            position: "absolute",
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            justifyContent: "center",
            gap: 10,
          }}
        >
          <Icon name={scene.icon || "gauge"} size={48} color={palette.accent} />
          <div
            style={{
              fontFamily: "Space Grotesk, Inter, sans-serif",
              fontSize: displayStat.length > 5 ? 88 : 114,
              fontWeight: 700,
              letterSpacing: "-0.04em",
              lineHeight: 0.95,
              color: palette.text,
            }}
          >
            {displayStat}
          </div>
          {scene.statLabel && (
            <div
              style={{
                fontFamily: "Inter, sans-serif",
                fontSize: 28,
                fontWeight: 500,
                color: palette.textMuted,
                maxWidth: 320,
              }}
            >
              {scene.statLabel}
            </div>
          )}
        </div>
      </div>

      {scene.subheadline && (
        <p
          style={{
            fontFamily: "Inter, sans-serif",
            fontSize: Math.round(34 * st.bodyScale),
            lineHeight: 1.38,
            color: st.subheadlineColor,
            margin: 0,
            maxWidth: 780,
            opacity: cardsIn,
          }}
        >
          {scene.subheadline}
        </p>
      )}

      {items.length > 0 && (
        <div
          style={{
            display: "flex",
            gap: 20,
            width: "100%",
            marginTop: 34,
            opacity: cardsIn,
            transform: `translateY(${(1 - cardsIn) * 20}px)`,
          }}
        >
          {items.slice(0, 2).map((item, idx) => (
            <div
              key={idx}
              style={{
                flex: 1,
                background: palette.bgCardGlass,
                border: `1px solid ${palette.border}`,
                borderRadius: st.cardRadius,
                padding: "26px 24px",
                display: "flex",
                flexDirection: "column",
                alignItems: "center",
                gap: 10,
              }}
            >
              <Icon name={item.icon} size={34} color={palette.accent2} />
              <div
                style={{
                  fontFamily: "Space Grotesk, Inter, sans-serif",
                  fontSize: 30,
                  fontWeight: 700,
                  color: palette.text,
                }}
              >
                {item.title}
              </div>
              {item.subtitle && (
                <div
                  style={{
                    fontFamily: "Inter, sans-serif",
                    fontSize: 22,
                    color: palette.textMuted,
                  }}
                >
                  {item.subtitle}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </AbsoluteFill>
  );
};
