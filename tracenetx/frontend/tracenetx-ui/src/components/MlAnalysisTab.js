import React from "react";
import { COLORS, RiskBadge, getRiskColor } from "./uiPrimitives";

export default function MlAnalysisTab({ mlLoading, mlData, onOpenEvidence }) {
  return (
    <div style={{ flex: 1, overflowY: "auto", padding: "24px", background: COLORS.navy }}>
      <div style={{ marginBottom: "24px" }}>
        <div style={{ color: COLORS.gold, fontFamily: "'IBM Plex Mono', monospace", fontSize: "0.7em", letterSpacing: "2px", marginBottom: "4px" }}>DETECT LAYER</div>
        <h2 style={{ color: COLORS.text, fontSize: "1.3em", fontWeight: "700", margin: 0 }}>ML Analysis</h2>
        <p style={{ color: COLORS.textMuted, fontSize: "0.8em", margin: "6px 0 0" }}>XGBoost + LightGBM + Random Forest ensemble · SHAP explainability</p>
      </div>
      {mlLoading && <div className="loading" role="status" aria-live="polite">Running ML pipeline...</div>}
      {mlData && (
        <>
          <div style={{ display: "flex", gap: "10px", marginBottom: "24px", flexWrap: "wrap" }}>
            {[
              ["CRITICAL", mlData.critical, COLORS.critical],
              ["HIGH", mlData.high, COLORS.high],
              ["MEDIUM", mlData.medium, COLORS.medium],
              ["LOW", mlData.low, COLORS.low],
              ["CLEAR", mlData.clear, COLORS.clear],
            ].map(([level, count, color]) => (
              <div key={level} style={{
                background: COLORS.navyCard, border: `1px solid ${COLORS.navyBorder}`,
                borderTop: `2px solid ${color}`,
                borderRadius: "6px", padding: "14px 20px", textAlign: "center", minWidth: "90px",
              }}>
                <div style={{ color, fontSize: "1.8em", fontWeight: "800", fontFamily: "'IBM Plex Mono', monospace" }}>{count}</div>
                <div style={{ color: COLORS.textMuted, fontSize: "0.65em", letterSpacing: "1px", marginTop: "2px", fontFamily: "'IBM Plex Mono', monospace" }}>{level}</div>
              </div>
            ))}
          </div>
          <div style={{ display: "flex", flexDirection: "column", gap: "10px" }}>
            {mlData.results.map((r) => (
              <div key={r.account_id} style={{
                background: COLORS.navyCard,
                border: `1px solid ${COLORS.navyBorder}`,
                borderLeft: `3px solid ${getRiskColor(r.risk_level)}`,
                borderRadius: "6px", padding: "16px",
              }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "10px" }}>
                  <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
                    <span style={{ color: getRiskColor(r.risk_level), fontWeight: "700", fontSize: "1em", fontFamily: "'IBM Plex Mono', monospace" }}>{r.account_id}</span>
                    <RiskBadge level={r.risk_level} />
                    {r.mule_type !== "N/A" && <span style={{ background: COLORS.navyAccent, color: COLORS.textDim, padding: "2px 8px", borderRadius: "3px", fontSize: "0.68em", fontFamily: "'IBM Plex Mono', monospace" }}>{r.mule_type}</span>}
                  </div>
                  <div style={{ display: "flex", alignItems: "center", gap: "10px" }}>
                    <div style={{ width: "100px", height: "4px", background: "#1A2035", borderRadius: "2px" }}>
                      <div style={{ width: `${r.risk_score}%`, height: "100%", background: getRiskColor(r.risk_level), borderRadius: "2px" }}></div>
                    </div>
                    <span style={{ color: getRiskColor(r.risk_level), fontWeight: "700", fontFamily: "'IBM Plex Mono', monospace", fontSize: "0.85em" }}>{r.risk_score.toFixed(1)}</span>
                  </div>
                </div>
                <div style={{ color: COLORS.textMuted, fontSize: "0.78em", marginBottom: "8px" }}>
                  <span style={{ color: COLORS.textDim }}>ACTION: </span>{r.recommended_action}
                </div>
                {r.flags.length > 0 && (
                  <div style={{ display: "flex", gap: "6px", flexWrap: "wrap", marginBottom: "8px" }}>
                    {r.flags.map((f, i) => (
                      <span key={i} style={{
                        background: COLORS.navyAccent, border: `1px solid ${COLORS.navyBorder}`,
                        color: COLORS.textDim, padding: "2px 8px", borderRadius: "12px", fontSize: "0.72em",
                        fontFamily: "'IBM Plex Mono', monospace",
                      }}>{f}</span>
                    ))}
                  </div>
                )}
                <div style={{ color: COLORS.textMuted, fontSize: "0.72em", fontStyle: "italic", borderTop: `1px solid ${COLORS.navyBorder}`, paddingTop: "8px", marginTop: "4px" }}>
                  SHAP · {r.shap_explanation}
                </div>
                <button type="button" onClick={() => onOpenEvidence(r.account_id)} style={{
                  marginTop: "10px", padding: "4px 14px",
                  background: "#C9A84C12", border: `1px solid ${COLORS.gold}88`,
                  color: COLORS.gold, borderRadius: "4px", cursor: "pointer",
                  fontSize: "0.72em", fontFamily: "'IBM Plex Mono', monospace",
                  letterSpacing: "0.5px",
                }}>⚡ EVIDENCE PACKAGE</button>
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
