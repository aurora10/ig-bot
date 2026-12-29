import React from "react";
import { AbsoluteFill } from "remotion";
import { BrandConfig, ReelScene, StyleOverride } from "../types";
import { SAFE_ZONE } from "../components/Backdrop";
import { Icon } from "../components/Icon";
import { Eyebrow, resolveStyle, useEnter } from "../components/Motion";

export const ComparisonScene: React.FC<{
  scene: ReelScene;
  brand: BrandConfig;
  globalStyle?: StyleOverride;
}> = ({ scene, brand, globalStyle }) => {
  const { palette } = brand;
  const st = resolveStyle(palette, globalStyle, scene.style);
  const headIn = useEnter(4, 18, 130);
  const topIn = useEnter(14, 17, 125);
  const botIn = useEnter(26, 17, 125);

  const left = scene.left || { label: "Zonder aanpak", icon: "x-circle", points: [] };
  const right = scene.right || { label: "Met ons", icon: "check-circle", points: [] };

  const renderCard = (
    data: typeof left,
    isPositive: boolean,
    progress: number
  ) => {
    const color = isPositive ? palette.accent : palette.danger;
    const bgTint = isPositive ? palette.accentSoft : palette.dangerSoft;
    return (
      <div
        style={{
          padding: "36px 36px",
          borderRadius: st.cardRadius,
          background: isPositive
            ? "linear-gradient(155deg, rgba(229,165,75,0.14), rgba(18,25,33,0.90))"
            : "rgba(18,25,33,0.78)",
          border: `2px solid ${isPositive ? palette.accent : "rgba(224,108,101,0.45)"}`,
          boxShadow: isPositive
            ? `0 22px 60px rgba(0,0,0,0.38), 0 0 36px ${palette.accentSoft}`
            : "0 16px 40px rgba(0,0,0,0.28)",
          opacity: progress,
          transform: `translateY(${(1 - progress) * 32}px)`,
        }}
      >
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 20,
            marginBottom: 26,
          }}
        >
          <div
            style={{
              width: 68,
              height: 68,
              borderRadius: 20,
              background: bgTint,
              border: `1.5px solid ${color}`,
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
            }}
          >
            <Icon name={data.icon} size={36} color={color} />
          </div>
          <span
            style={{
              fontFamily: "Space Grotesk, Inter, sans-serif",
              fontSize: 36,
              fontWeight: 700,
              color: palette.text,
            }}
          >
            {data.label}
          </span>
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
          {data.points.slice(0, 3).map((pt, idx) => (
            <div key={idx} style={{ display: "flex", alignItems: "center", gap: 18 }}>
              <Icon name={isPositive ? "check" : "x"} size={28} color={color} strokeWidth={2.6} />
              <span
                style={{
                  fontFamily: "Inter, sans-serif",
                  fontSize: 30,
                  lineHeight: 1.3,
                  color: isPositive ? palette.text : palette.textMuted,
                }}
              >
                {pt}
              </span>
            </div>
          ))}
        </div>
      </div>
    );
  };

  return (
    <AbsoluteFill
      style={{
        paddingTop: SAFE_ZONE.top + 82,
        paddingBottom: SAFE_ZONE.bottom,
        paddingLeft: SAFE_ZONE.left,
        paddingRight: SAFE_ZONE.right,
        display: "flex",
        flexDirection: "column",
        justifyContent: "center",
        gap: 32,
      }}
    >
      <div>
        <Eyebrow text={scene.eyebrow} accent={st.accentColor} delay={2} />
        <h2
          style={{
            fontFamily: "Space Grotesk, Inter, sans-serif",
            fontSize: Math.round(64 * st.headlineScale),
            fontWeight: 700,
            lineHeight: 1.05,
            letterSpacing: "-0.025em",
            color: st.headlineColor,
            margin: 0,
            opacity: headIn,
            transform: `translateY(${(1 - headIn) * 24}px)`,
          }}
        >
          {scene.headline}
        </h2>
      </div>

      {renderCard(left, false, topIn)}
      {renderCard(right, true, botIn)}
    </AbsoluteFill>
  );
};
