import React from "react";

export const COLORS = {
  critical: "#FF2D2D",
  high: "#FF6B00",
  medium: "#FFB800",
  low: "#00C853",
  clear: "#00C853",
  gold: "#C9A84C",
  navy: "#0A0E1A",
  navyCard: "#0D1220",
  navyBorder: "#1A2035",
  navyAccent: "#151B2E",
  text: "#E2E8F0",
  textMuted: "#64748B",
  textDim: "#94A3B8",
};

export const getRiskColor = (level) => {
  const map = { CRITICAL: COLORS.critical, HIGH: COLORS.high, MEDIUM: COLORS.medium, LOW: COLORS.low, CLEAR: COLORS.clear };
  return map[level] || COLORS.textMuted;
};

export const getRiskBg = (level) => {
  const map = { CRITICAL: "#1A0505", HIGH: "#1A0D00", MEDIUM: "#1A1400", LOW: "#051A0D", CLEAR: "#051A0D" };
  return map[level] || "#0D1220";
};

export const SectionCard = ({ color = COLORS.gold, title, subtitle, children, empty }) => (
  <div style={{
    background: COLORS.navyCard,
    border: `1px solid ${COLORS.navyBorder}`,
    borderLeft: `3px solid ${color}`,
    borderRadius: "6px",
    padding: "20px 24px",
    marginBottom: "16px",
  }}>
    <div style={{ marginBottom: "14px" }}>
      <div style={{ display: "flex", alignItems: "center", gap: "10px", marginBottom: "4px" }}>
        <div style={{ width: "6px", height: "6px", borderRadius: "50%", background: color, boxShadow: `0 0 6px ${color}` }} />
        <span style={{ color, fontFamily: "'IBM Plex Mono', monospace", fontSize: "0.72em", letterSpacing: "2px", fontWeight: "600", textTransform: "uppercase" }}>{title}</span>
      </div>
      {subtitle && <div style={{ color: COLORS.textMuted, fontSize: "0.78em", paddingLeft: "16px" }}>{subtitle}</div>}
    </div>
    {empty
      ? <div style={{ color: COLORS.textMuted, fontSize: "0.82em", fontStyle: "italic", padding: "8px 0" }}>No data detected</div>
      : children}
  </div>
);

export const RiskBadge = ({ level }) => (
  <span style={{
    background: getRiskColor(level),
    color: "#000",
    padding: "2px 10px",
    borderRadius: "3px",
    fontSize: "0.68em",
    fontWeight: "800",
    fontFamily: "'IBM Plex Mono', monospace",
    letterSpacing: "1px",
  }}>{level}</span>
);

export const DataRow = ({ label, value, color }) => (
  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", padding: "4px 0", borderBottom: `1px solid ${COLORS.navyBorder}` }}>
    <span style={{ color: COLORS.textMuted, fontSize: "0.78em", fontFamily: "'IBM Plex Mono', monospace" }}>{label}</span>
    <span style={{ color: color || COLORS.text, fontSize: "0.82em", fontFamily: "'IBM Plex Mono', monospace", fontWeight: "600" }}>{value}</span>
  </div>
);
