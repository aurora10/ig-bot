import React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame } from "remotion";
import { BrandConfig, ReelScene, StyleOverride } from "../types";
import { SAFE_ZONE } from "../components/Backdrop";
import { Icon } from "../components/Icon";
import { Eyebrow, resolveStyle, useEnter } from "../components/Motion";

export const StepTimelineScene: React.FC<{
  scene: ReelScene;
  brand: BrandConfig;
  globalStyle?: StyleOverride;
}> = ({ scene, brand, globalStyle }) => {
  const frame = useCurrentFrame();
  const { palette } = brand;
  const st = resolveStyle(palette, globalStyle, scene.style);
  const headIn = useEnter(4, 18, 130);
  const steps = scene.steps || [];
  const lineProgress = interpolate(frame, [12, 58], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });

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
          fontSize: Math.round(66 * st.headlineScale),
          fontWeight: 700,
          lineHeight: 1.05,
          letterSpacing: "-0.025em",
          color: st.headlineColor,
          margin: 0,
          marginBottom: 52,
          opacity: headIn,
          transform: `translateY(${(1 - headIn) * 26}px)`,
        }}
      >
        {scene.headline}
      </h2>

      <div style={{ position: "relative", display: "flex", flexDirection: "column", gap: 38 }}>
        {/* Vertical animated timeline rail */}
        <div
          style={{
            position: "absolute",
            left: 44,
            top: 44,
            bottom: 44,
            width: 4,
            borderRadius: 99,
            background: "rgba(244,239,230,0.12)",
          }}
        >
          <div
            style={{
              width: "100%",
              height: `${Math.round(lineProgress * 100)}%`,
              borderRadius: 99,
              background: `linear-gradient(180deg, ${palette.accent}, ${palette.accent2})`,
            }}
          />
        </div>

        {steps.slice(0, 4).map((step, idx) => {
          const p = useEnter(14 + idx * 12, 17, 130);
          return (
            <div
              key={idx}
              style={{
                position: "relative",
                display: "flex",
                alignItems: "center",
                gap: 30,
                opacity: p,
                transform: `translateY(${(1 - p) * 26}px)`,
              }}
            >
              <div
                style={{
                  width: 92,
                  height: 92,
                  minWidth: 92,
                  borderRadius: 99,
                  background: palette.bgElevated,
                  border: `2.5px solid ${idx % 2 === 0 ? palette.accent : palette.accent2}`,
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "center",
                  boxShadow: "0 12px 32px rgba(0,0,0,0.4)",
                  zIndex: 2,
                }}
              >
                <Icon
                  name={step.icon}
                  size={40}
                  color={idx % 2 === 0 ? palette.accent : palette.accent2}
                />
              </div>

              <div
                style={{
                  flex: 1,
                  padding: "24px 30px",
                  borderRadius: st.cardRadius,
                  background: palette.bgCardGlass,
                  border: `1px solid ${palette.border}`,
                }}
              >
                <div
                  style={{
                    fontFamily: "Space Grotesk, Inter, sans-serif",
                    fontSize: 20,
                    fontWeight: 700,
                    letterSpacing: "0.14em",
                    textTransform: "uppercase",
                    color: idx % 2 === 0 ? palette.accent : palette.accent2,
                    marginBottom: 6,
                  }}
                >
                  {step.step}
                </div>
                <div
                  style={{
                    fontFamily: "Space Grotesk, Inter, sans-serif",
                    fontSize: 34,
                    fontWeight: 700,
                    color: palette.text,
                    lineHeight: 1.15,
                    marginBottom: step.detail ? 8 : 0,
                  }}
                >
                  {step.title}
                </div>
                {step.detail && (
                  <div
                    style={{
                      fontFamily: "Inter, sans-serif",
                      fontSize: Math.round(25 * st.bodyScale),
                      lineHeight: 1.32,
                      color: st.subheadlineColor,
                    }}
                  >
                    {step.detail}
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
