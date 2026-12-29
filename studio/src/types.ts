export type SceneType =
  | "hero_hook"
  | "stat_showcase"
  | "icon_list"
  | "step_timeline"
  | "comparison"
  | "bento_grid"
  | "cta_outro";

export type BackgroundMode = "blueprint" | "photo" | "video" | "beams";

export interface BrandPalette {
  bg: string;
  bgElevated: string;
  bgCardGlass: string;
  text: string;
  textMuted: string;
  accent: string;
  accentSoft: string;
  accent2: string;
  accent2Soft: string;
  danger: string;
  dangerSoft: string;
  border: string;
  gridLine: string;
}

export interface BrandConfig {
  id: string;
  name: string;
  handle: string;
  website: string;
  cta_footer: string;
  language?: string;
  palette: BrandPalette;
  default_cta_label?: string;
}

export interface IconItem {
  icon: string;
  title: string;
  subtitle?: string;
  value?: string;
  tone?: "accent" | "accent2" | "neutral" | "danger";
}

export interface StepItem {
  icon: string;
  step: string;
  title: string;
  detail?: string;
}

export interface ComparisonSide {
  label: string;
  icon: string;
  points: string[];
}

export interface StyleOverride {
  headlineColor?: string;
  subheadlineColor?: string;
  accentColor?: string;
  headlineScale?: number;
  bodyScale?: number;
  scrimOpacity?: number;
  cardRadius?: number;
}

export interface ReelScene {
  id: string;
  type: SceneType;
  durationSec: number;
  eyebrow?: string;
  headline: string;
  subheadline?: string;
  icon?: string;
  background?: BackgroundMode;
  backgroundAsset?: string;
  style?: StyleOverride;
  // stat_showcase
  statValue?: string;
  statTarget?: number;
  statPrefix?: string;
  statSuffix?: string;
  statLabel?: string;
  statProgress?: number; // 0..100 for animated ring
  // icon_list / bento_grid
  items?: IconItem[];
  // step_timeline
  steps?: StepItem[];
  // comparison
  left?: ComparisonSide;
  right?: ComparisonSide;
  // cta_outro
  ctaLabel?: string;
  ctaSubtext?: string;
}

export interface ReelSpec {
  id: string;
  title: string;
  prompt?: string;
  fps: number;
  width: number;
  height: number;
  brand: BrandConfig;
  backgroundAsset?: string;
  caption?: string;
  hashtags?: string[];
  audioAsset?: string;
  audioVolume?: number;
  showSafeZones?: boolean;
  style?: StyleOverride;
  scenes: ReelScene[];
}
