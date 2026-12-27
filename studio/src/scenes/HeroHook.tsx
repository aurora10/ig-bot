import React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { BrandConfig, ReelScene } from "../types";
import { SAFE_ZONE } from "../components/Backdrop";
import { Icon } from "../components/Icon";
import { Eyebrow, useEnter } from "../components/Motion";

export const HeroHookScene: React.FC<{ scene: ReelScene; brand: BrandConfig }> = ({
  scene,
  brand,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const { palette } = brand;

  const badgeIn = useEnter(2, 16, 125);
  const titleIn = useEnter(9, 18, 130);
  const barIn = useEnter(18, 18, 120);
  const subIn = useEnter(22, 18, 120);

  // Continuous gentle pulse ring behind hero icon
  const pulse = ((frame / fps) * 0.75) % 1;
  const ringScale = interpolate(pulse, [0, 1], [1, 1.85]);
  const ringOpacity = interpolate(pulse, [0, 0.25, 1], [0, 0.5, 0]);

  return (
    <AbsoluteFill
      style={{
        paddingTop: SAFE_ZONE.top + 88,
        paddingBottom: SAFE_ZONE.bottom,
        paddingLeft: SAFE_ZONE.left,
        paddingRight: SAFE_ZONE.right,
        display: "flex",
        flexDirection: "column",
        justifyContent: "center",
        alignItems: "flex-start",
      }}
    >
      {/* Focal icon badge with subtle radar pulse */}
      <div
        style={{
          position: "relative",
          width: 152,
          height: 152,
          marginBottom: 56,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          transform: `scale(${interpolate(badgeIn, [0, 1], [0.65, 1])})`,
          opacity: badgeIn,
        }}
      >
        <div
          style={{
            position: "absolute",
            inset: 0,
            borderRadius: 42,
            border: `2px solid ${palette.accent}`,
            transform: `scale(${ringScale})`,
            opacity: ringOpacity,
          }}
        />
        <div
          style={{
            width: 152,
            height: 152,
            borderRadius: 42,
            background: `linear-gradient(145deg, ${palette.accentSoft}, rgba(23,32,41,0.92))`,
            border: `2px solid ${palette.accent}`,
            boxShadow: `0 24px 60px rgba(0,0,0,0.45), 0 0 40px ${palette.accentSoft}`,
            display: "flex",
            alignItems: "center",
            justifyContent: "center",
          }}
        >
          <Icon name={scene.icon || "hard-hat"} size={74} color={palette.accent} strokeWidth={1.9} />
        </div>
      </div>

      <Eyebrow text={scene.eyebrow} accent={palette.accent} delay={6} />

      <h1
        style={{
          fontFamily: "Space Grotesk, Inter, sans-serif",
          fontSize: 96,
          fontWeight: 700,
          lineHeight: 0.98,
          letterSpacing: "-0.03em",
          color: palette.text,
          margin: 0,
          maxWidth: 860,
          textWrap: "balance",
          opacity: titleIn,
          transform: `translateY(${(1 - titleIn) * 34}px)`,
        }}
      >
        {scene.headline}
      </h1>

      <div
        style={{
          width: Math.round(140 * barIn),
          height: 8,
          borderRadius: 99,
          background: `linear-gradient(90deg, ${palette.accent}, ${palette.accent2})`,
          marginTop: 40,
          marginBottom: 34,
        }}
      />

      {scene.subheadline && (
        <p
          style={{
            fontFamily: "Inter, sans-serif",
            fontSize: 38,
            fontWeight: 400,
            lineHeight: 1.38,
            color: palette.textMuted,
            margin: 0,
            maxWidth: 820,
            textWrap: "balance",
            opacity: subIn,
            transform: `translateY(${(1 - subIn) * 24}px)`,
          }}
        >
          {scene.subheadline}
        </p>
      )}
    </AbsoluteFill>
  );
};
