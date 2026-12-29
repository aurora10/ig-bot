import React from "react";
import { AbsoluteFill, interpolate } from "remotion";
import { BrandConfig, ReelScene, StyleOverride } from "../types";
import { SAFE_ZONE } from "../components/Backdrop";
import { Icon } from "../components/Icon";
import { Eyebrow, resolveStyle, useEnter } from "../components/Motion";

export const BentoGridScene: React.FC<{
  scene: ReelScene;
  brand: BrandConfig;
  globalStyle?: StyleOverride;
}> = ({ scene, brand, globalStyle }) => {
  const { palette } = brand;
  const st = resolveStyle(palette, globalStyle, scene.style);
  const headIn = useEnter(4, 18, 130);
  const items = scene.items || [];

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
          marginBottom: 44,
          opacity: headIn,
          transform: `translateY(${(1 - headIn) * 26}px)`,
        }}
      >
        {scene.headline}
      </h2>

      <div
        style={{
          display: "grid",
          gridTemplateColumns: "1fr 1fr",
          gap: 24,
        }}
      >
        {items.slice(0, 4).map((item, idx) => {
          const p = useEnter(12 + idx * 8, 17, 130);
          const isAlt = idx === 1 || idx === 2;
          const accentColor = isAlt ? palette.accent2 : palette.accent;
          const accentBg = isAlt ? palette.accent2Soft : palette.accentSoft;
          return (
            <div
              key={idx}
              style={{
                padding: "36px 28px",
                borderRadius: st.cardRadius,
                background: palette.bgCardGlass,
                border: `1px solid ${palette.border}`,
                backdropFilter: "blur(18px)",
                display: "flex",
                flexDirection: "column",
                justifyContent: "space-between",
                minHeight: 330,
                boxShadow: "0 18px 40px rgba(0,0,0,0.3)",
                opacity: p,
                transform: `scale(${interpolate(p, [0, 1], [0.88, 1])}) translateY(${(1 - p) * 24}px)`,
              }}
            >
              <div
                style={{
                  width: 82,
                  height: 82,
                  borderRadius: 24,
                  background: accentBg,
                  border: `1.5px solid ${accentColor}`,
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                }}
              >
                <Icon name={item.icon} size={40} color={accentColor} />
              </div>

              <div style={{ marginTop: 28 }}>
                {item.value && (
                  <div
                    style={{
                      fontFamily: "Space Grotesk, Inter, sans-serif",
                      fontSize: 54,
                      fontWeight: 700,
                      letterSpacing: "-0.03em",
                      color: accentColor,
                      lineHeight: 1.0,
                      marginBottom: 10,
                    }}
                  >
                    {item.value}
                  </div>
                )}
                <div
                  style={{
                    fontFamily: "Space Grotesk, Inter, sans-serif",
                    fontSize: 32,
                    fontWeight: 700,
                    lineHeight: 1.16,
                    color: palette.text,
                    marginBottom: item.subtitle ? 10 : 0,
                  }}
                >
                  {item.title}
                </div>
                {item.subtitle && (
                  <div
                    style={{
                      fontFamily: "Inter, sans-serif",
                      fontSize: Math.round(23 * st.bodyScale),
                      lineHeight: 1.32,
                      color: st.subheadlineColor,
                    }}
                  >
                    {item.subtitle}
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};
