import React from "react";
import { COLORS, RiskBadge, getRiskColor } from "./uiPrimitives";

const ROLE_COLOR = {
  CRIMINAL: "#FF2D2D",
  DEALER: "#FF2D2D",
  RECRUITER: "#FFA000",
  INTERMEDIARY: "#FFD600",
  CRYPTO: "#FF6B00",
  MULE: "#00C853",
};

export default function TemporalTab({ temporalLoading, temporalData }) {
  return (
    <div style={{ flex: 1, overflowY: "auto", padding: "24px", background: COLORS.navy }}>
      <div style={{ marginBottom: "24px" }}>
        <div style={{ color: COLORS.gold, fontFamily: "'IBM Plex Mono', monospace", fontSize: "0.7em", letterSpacing: "2px", marginBottom: "4px" }}>LIFECYCLE LAYER</div>
        <h2 style={{ color: COLORS.text, fontSize: "1.3em", fontWeight: "700", margin: 0 }}>Temporal Analysis</h2>
        <p style={{ color: COLORS.textMuted, fontSize: "0.8em", margin: "6px 0 0" }}>Rule-based sequence detection — Dormant reactivation · Delayed layering · Velocity spikes · Smurfing · Rapid forwarding</p>
      </div>
      {temporalLoading && <div className="loading" role="status" aria-live="polite">Running temporal analysis...</div>}
      {temporalData && (
        <>
          <div style={{ background: COLORS.navyCard, border: `1px solid ${COLORS.navyBorder}`, borderRadius: "6px", padding: "14px 20px", marginBottom: "20px", display: "flex", alignItems: "center", gap: "10px" }}>
            <span style={{ color: COLORS.gold, fontWeight: "800", fontSize: "1.4em", fontFamily: "'IBM Plex Mono', monospace" }}>{temporalData.total_flagged}</span>
            <span style={{ color: COLORS.textMuted, fontSize: "0.82em" }}>accounts flagged with temporal anomaly patterns</span>
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: "10px" }}>
            {temporalData.results.map((r) => {
              const roleOn = !!r.role;
              const accent = roleOn ? ROLE_COLOR[r.role] : getRiskColor(r.temporal_risk_level);
              return (
                <div key={r.account_id} style={{ background: COLORS.navyCard, border: `1px solid ${COLORS.navyBorder}`, borderLeft: `3px solid ${accent}`, borderRadius: "6px", padding: "16px" }}>
                  <div style={{ display: "flex", justifyContent: "space-between", marginBottom: "12px" }}>
                    <span style={{ color: accent, fontWeight: "700", fontSize: "1em", fontFamily: "'IBM Plex Mono', monospace" }}>{r.account_id}</span>
                    {roleOn
                      ? <span style={{ background: accent + "22", border: `1px solid ${accent}`, color: accent, padding: "3px 10px", borderRadius: "4px", fontSize: "0.72em", fontWeight: "700", fontFamily: "'IBM Plex Mono', monospace" }}>{r.role}</span>
                      : <RiskBadge level={r.temporal_risk_level} />}
                  </div>
                  {r.patterns_detected.map((p, i) => (
                    <div key={i} style={{ background: COLORS.navyAccent, border: `1px solid ${COLORS.navyBorder}`, borderLeft: `2px solid ${getRiskColor(p.severity)}`, borderRadius: "4px", padding: "10px 12px", marginBottom: "8px" }}>
                      <div style={{ color: getRiskColor(p.severity), fontWeight: "700", fontSize: "0.78em", fontFamily: "'IBM Plex Mono', monospace" }}>{p.pattern}</div>
                      <div style={{ color: COLORS.textDim, fontSize: "0.78em", marginTop: "4px" }}>{p.description}</div>
                      <div style={{ color: COLORS.textMuted, fontSize: "0.72em", marginTop: "4px", fontStyle: "italic" }}>{p.alert}</div>
                    </div>
                  ))}
                  <div style={{ marginTop: "12px" }}>
                    <div style={{ color: COLORS.textMuted, fontSize: "0.65em", letterSpacing: "1px", fontFamily: "'IBM Plex Mono', monospace", marginBottom: "6px" }}>TIMELINE</div>
                    <div style={{ display: "flex", gap: "6px", flexWrap: "wrap" }}>
                      {r.timeline_summary.map((t, i) => (
                        <span key={i} style={{ background: COLORS.navyAccent, border: `1px solid ${t.type === "INCOMING" ? COLORS.low : COLORS.critical}`, color: t.type === "INCOMING" ? COLORS.low : COLORS.critical, padding: "3px 8px", borderRadius: "3px", fontSize: "0.68em", fontFamily: "'IBM Plex Mono', monospace" }}>
                          {t.direction} ₹{(t.amount / 1000).toFixed(0)}K {t.time?.slice(5, 16)}
                        </span>
                      ))}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </>
      )}
    </div>
  );
}
