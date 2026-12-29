import React from "react";
import { AbsoluteFill, Audio, Sequence, staticFile, useCurrentFrame, useVideoConfig } from "remotion";
import { ReelScene, ReelSpec, StyleOverride } from "./types";
import { Backdrop } from "./components/Backdrop";
import { SceneFade, StoryChrome, resolveStyle } from "./components/Motion";
import { SafeZoneOverlay } from "./components/SafeZoneOverlay";
import { HeroHookScene } from "./scenes/HeroHook";
import { StatShowcaseScene } from "./scenes/StatShowcase";
import { IconListScene } from "./scenes/IconList";
import { StepTimelineScene } from "./scenes/StepTimeline";
import { ComparisonScene } from "./scenes/Comparison";
import { BentoGridScene } from "./scenes/BentoGrid";
import { CtaOutroScene } from "./scenes/CtaOutro";

const renderSceneContent = (scene: ReelScene, spec: ReelSpec) => {
  const brand = spec.brand;
  const gStyle: StyleOverride | undefined = spec.style;
  switch (scene.type) {
    case "hero_hook":
      return <HeroHookScene scene={scene} brand={brand} globalStyle={gStyle} />;
    case "stat_showcase":
      return <StatShowcaseScene scene={scene} brand={brand} globalStyle={gStyle} />;
    case "icon_list":
      return <IconListScene scene={scene} brand={brand} globalStyle={gStyle} />;
    case "step_timeline":
      return <StepTimelineScene scene={scene} brand={brand} globalStyle={gStyle} />;
    case "comparison":
      return <ComparisonScene scene={scene} brand={brand} globalStyle={gStyle} />;
    case "bento_grid":
      return <BentoGridScene scene={scene} brand={brand} globalStyle={gStyle} />;
    case "cta_outro":
      return <CtaOutroScene scene={scene} brand={brand} globalStyle={gStyle} />;
    default:
      return <HeroHookScene scene={scene} brand={brand} globalStyle={gStyle} />;
  }
};

const SceneWrapper: React.FC<{
  scene: ReelScene;
  spec: ReelSpec;
  sceneIndex: number;
  totalScenes: number;
}> = ({ scene, spec, sceneIndex, totalScenes }) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const progress = Math.min(1, Math.max(0, frame / Math.max(1, durationInFrames - 1)));
  const bgAsset = scene.backgroundAsset || spec.backgroundAsset;
  const isVid = Boolean(bgAsset && /\.(mp4|mov|m4v|webm)(\?|$)/i.test(bgAsset));
  const bgMode =
    scene.background || (bgAsset ? (isVid ? "video" : "photo") : "blueprint");

  const st = resolveStyle(spec.brand.palette, spec.style, scene.style);

  return (
    <SceneFade isFirst={sceneIndex === 0} isLast={sceneIndex === totalScenes - 1}>
      <Backdrop
        mode={bgMode}
        palette={spec.brand.palette}
        asset={bgAsset}
        sceneIndex={sceneIndex}
        scrimOpacity={st.scrimOpacity}
      />
      <StoryChrome
        brand={spec.brand}
        sceneIndex={sceneIndex}
        totalScenes={totalScenes}
        sceneProgress={progress}
      />
      {renderSceneContent(scene, spec)}
    </SceneFade>
  );
};

export const InfographicReel: React.FC<{ spec: ReelSpec }> = ({ spec }) => {
  const { fps } = useVideoConfig();
  let offset = 0;

  return (
    <AbsoluteFill style={{ backgroundColor: spec.brand.palette.bg }}>
      {spec.audioAsset && (
        <Audio
          src={
            spec.audioAsset.startsWith("http")
              ? spec.audioAsset
              : staticFile(spec.audioAsset.replace(/^\/+/, ""))
          }
          volume={spec.audioVolume ?? 0.9}
        />
      )}

      {spec.scenes.map((scene, idx) => {
        const durFrames = Math.max(Math.round(scene.durationSec * fps), 30);
        const start = offset;
        offset += durFrames;
        return (
          <Sequence key={scene.id || idx} from={start} durationInFrames={durFrames}>
            <SceneWrapper
              scene={scene}
              spec={spec}
              sceneIndex={idx}
              totalScenes={spec.scenes.length}
            />
          </Sequence>
        );
      })}

      {spec.showSafeZones && <SafeZoneOverlay />}
    </AbsoluteFill>
  );
};
