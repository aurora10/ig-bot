import React from "react";
import { AbsoluteFill } from "remotion";
import { SAFE_ZONE } from "./Backdrop";

/** Toggleable Instagram Reels UI safe-zone mask for preview & QA. */
export const SafeZoneOverlay: React.FC = () => {
  const red = "rgba(255, 68, 68, 0.22)";
  const stroke = "rgba(255, 110, 110, 0.75)";
  return (
    <AbsoluteFill style={{ pointerEvents: "none", zIndex: 99 }}>
      {/* Top header UI zone */}
      <div
        style={{
          position: "absolute",
          top: 0,
          left: 0,
          right: 0,
          height: SAFE_ZONE.top,
          background: red,
          borderBottom: `2px dashed ${stroke}`,
          display: "flex",
          alignItems: "flex-end",
          justifyContent: "center",
          paddingBottom: 14,
          color: "#fff",
          fontSize: 22,
          fontWeight: 700,
          fontFamily: "Inter, sans-serif",
        }}
      >
        IG TOP UI (avoid text)
      </div>

      {/* Bottom caption/profile/audio zone */}
      <div
        style={{
          position: "absolute",
          bottom: 0,
          left: 0,
          right: 0,
          height: SAFE_ZONE.bottom,
          background: red,
          borderTop: `2px dashed ${stroke}`,
          display: "flex",
          alignItems: "flex-start",
          justifyContent: "center",
          paddingTop: 18,
          color: "#fff",
          fontSize: 22,
          fontWeight: 700,
          fontFamily: "Inter, sans-serif",
        }}
      >
        IG CAPTION / HANDLE / AUDIO ZONE
      </div>

      {/* Right-side action rail */}
      <div
        style={{
          position: "absolute",
          top: SAFE_ZONE.top,
          bottom: SAFE_ZONE.bottom,
          right: 0,
          width: SAFE_ZONE.right,
          background: red,
          borderLeft: `2px dashed ${stroke}`,
          display: "flex",
          flexDirection: "column",
          justifyContent: "flex-end",
          alignItems: "center",
          paddingBottom: 42,
          gap: 34,
          color: "#fff",
          fontSize: 18,
          fontWeight: 700,
          fontFamily: "Inter, sans-serif",
        }}
      >
        <span>♥</span>
        <span>💬</span>
        <span>↗</span>
        <span>⋮</span>
      </div>

      {/* Left margin guide */}
      <div
        style={{
          position: "absolute",
          top: SAFE_ZONE.top,
          bottom: SAFE_ZONE.bottom,
          left: 0,
          width: SAFE_ZONE.left,
          borderRight: `1px dashed rgba(255,255,255,0.35)`,
        }}
      />
    </AbsoluteFill>
  );
};
