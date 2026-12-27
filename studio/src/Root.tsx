import React from "react";
import { Composition } from "remotion";
import "@fontsource/inter/400.css";
import "@fontsource/inter/500.css";
import "@fontsource/inter/600.css";
import "@fontsource/inter/700.css";
import "@fontsource/space-grotesk/500.css";
import "@fontsource/space-grotesk/600.css";
import "@fontsource/space-grotesk/700.css";
import { InfographicReel } from "./InfographicReel";
import { SAMPLE_SPEC } from "./sampleSpec";
import { ReelSpec } from "./types";

export const RemotionRoot: React.FC = () => {
  return (
    <Composition
      id="InfographicReel"
      component={InfographicReel}
      fps={30}
      width={1080}
      height={1920}
      durationInFrames={30 * 18}
      defaultProps={{ spec: SAMPLE_SPEC }}
      calculateMetadata={({ props }) => {
        const spec = (props?.spec || SAMPLE_SPEC) as ReelSpec;
        const fps = spec.fps || 30;
        const totalFrames = spec.scenes.reduce(
          (sum, s) => sum + Math.max(Math.round((s.durationSec || 3.5) * fps), 30),
          0
        );
        return {
          fps,
          width: spec.width || 1080,
          height: spec.height || 1920,
          durationInFrames: Math.max(totalFrames, 90),
        };
      }}
    />
  );
};
