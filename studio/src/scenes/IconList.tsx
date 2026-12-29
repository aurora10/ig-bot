import React from "react";
import { AbsoluteFill } from "remotion";
import { BrandConfig, ReelScene, StyleOverride } from "../types";
import { SAFE_ZONE } from "../components/Backdrop";
import { Icon } from "../components/Icon";
import { Eyebrow, resolveStyle, useEnter } from "../components/Motion";

export const IconListScene: React.FC<{
  scene: ReelScene;
  brand: BrandConfig;
  globalStyle?: StyleOverride;
}> = ({ scene, brand, globalStyle }) => {
  const { palette } = brand;
  const st = resolveStyle(palette, globalStyle, scene.style);
  const headIn = useEnter(4, 18, 130);
  const items = scene.items || [];

  const toneColors = (tone?: string) => {
    if (tone === "accent2") return { fg: palette.accent2, bg: palette.accent2Soft };
    if (tone === "danger") return { fg: palette.danger, bg: palette.dangerSoft };
    if (tone === "neutral") return { fg: palette.text, bg: "rgba(244,239,230,0.09)" };
    return { fg: palette.accent, bg: palette.accentSoft };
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
      }}
    >
      <Eyebrow text={scene.eyebrow} accent={st.accentColor} delay={2} />

      <h2
        style={{
          fontFamily: "Space Grotesk, Inter, sans-serif",
          fontSize: Math.round(68 * st.headlineScale),
          fontWeight: 700,
          lineHeight: 1.04,
          letterSpacing: "-0.025em",
          color: st.headlineColor,
          margin: 0,
          marginBottom: 46,
          opacity: headIn,
          transform: `translateY(${(1 - headIn) * 26}px)`,
        }}
      >
        {scene.headline}
      </h2>

      <div style={{ display: "flex", flexDirection: "column", gap: 26 }}>
        {items.slice(0, 4).map((item, idx) => {
          const p = useEnter(14 + idx * 10, 17, 130);
          const c = toneColors(item.tone);
          return (
            <div
              key={idx}
              style={{
                display: "flex",
                alignItems: "center",
                gap: 28,
                padding: "30px 32px",
                borderRadius: st.cardRadius,
                background: palette.bgCardGlass,
                border: `1px solid ${palette.border}`,
                backdropFilter: "blur(18px)",
                boxShadow: "0 18px 42px rgba(0,0,0,0.28)",
                opacity: p,
                transform: `translateX(${(1 - p) * 48}px)`,
              }}
            >
              <div
                style={{
                  width: 88,
                  height: 88,
                  minWidth: 88,
                  borderRadius: 24,
                  background: c.bg,
                  border: `1.5px solid ${c.fg}`,
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                }}
              >
                <Icon name={item.icon} size={42} color={c.fg} strokeWidth={2} />
              </div>

              <div style={{ flex: 1, minWidth: 0 }}>
                <div
                  style={{
                    fontFamily: "Space Grotesk, Inter, sans-serif",
                    fontSize: 36,
                    fontWeight: 700,
                    lineHeight: 1.12,
                    color: palette.text,
                    marginBottom: item.subtitle ? 8 : 0,
                  }}
                >
                  {item.title}
                </div>
                {item.subtitle && (
                  <div
                    style={{
                      fontFamily: "Inter, sans-serif",
                      fontSize: Math.round(27 * st.bodyScale),
                      lineHeight: 1.32,
                      color: st.subheadlineColor,
                    }}
                  >
                    {item.subtitle}
                  </div>
                )}
              </div>

              {item.value && (
                <div
                  style={{
                    fontFamily: "Space Grotesk, Inter, sans-serif",
                    fontSize: 32,
                    fontWeight: 700,
                    color: c.fg,
                    paddingLeft: 12,
                  }}
                >
                  {item.value}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};
