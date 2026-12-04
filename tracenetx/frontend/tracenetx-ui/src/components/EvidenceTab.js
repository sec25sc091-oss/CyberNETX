import React from "react";
import { COLORS, SectionCard, getRiskColor, getRiskBg } from "./uiPrimitives";

export default function EvidenceTab({ evidenceLoading, evidenceData, onBack }) {
  return (
    <div style={{ flex: 1, overflowY: "auto", padding: "24px", background: COLORS.navy }}>
      <button type="button" onClick={onBack} style={{ marginBottom: "16px", padding: "6px 16px", background: "#C9A84C12", border: `1px solid ${COLORS.gold}88`, color: COLORS.gold, borderRadius: "4px", cursor: "pointer", fontSize: "0.75em", fontFamily: "'IBM Plex Mono', monospace" }}>BACK TO ML ANALYSIS</button>
      <div style={{ marginBottom: "24px" }}>
        <div style={{ color: COLORS.gold, fontFamily: "'IBM Plex Mono', monospace", fontSize: "0.7em", letterSpacing: "2px", marginBottom: "4px" }}>ACT LAYER</div>
        <h2 style={{ color: COLORS.text, fontSize: "1.3em", fontWeight: "700", margin: 0 }}>Evidence Package</h2>
      </div>
      {evidenceLoading && <div className="loading" role="status" aria-live="polite">Generating court-ready evidence package...</div>}
      {evidenceData && (
        <div style={{ display: "flex", flexDirection: "column", gap: "16px" }}>
          <div style={{ background: COLORS.navyCard, border: `1px solid ${COLORS.navyBorder}`, borderRadius: "6px", padding: "16px 20px", display: "flex", justifyContent: "space-between", alignItems: "center" }}>
            <div>
              <div style={{ color: COLORS.textMuted, fontSize: "0.65em", letterSpacing: "1px", fontFamily: "'IBM Plex Mono', monospace" }}>EVIDENCE ID</div>
              <div style={{ color: COLORS.gold, fontFamily: "'IBM Plex Mono', monospace", fontSize: "0.85em", marginTop: "2px" }}>{evidenceData.evidence_id}</div>
            </div>
            <div style={{ color: COLORS.textMuted, fontSize: "0.72em", fontFamily: "'IBM Plex Mono', monospace" }}>{evidenceData.generated_at}</div>
          </div>
          <div style={{ background: getRiskBg(evidenceData.account_summary?.risk_level), border: `1px solid ${getRiskColor(evidenceData.account_summary?.risk_level)}44`, borderLeft: `3px solid ${getRiskColor(evidenceData.account_summary?.risk_level)}`, borderRadius: "6px", padding: "20px" }}>
            <div style={{ color: COLORS.textMuted, fontSize: "0.65em", letterSpacing: "1px", fontFamily: "'IBM Plex Mono', monospace", marginBottom: "8px" }}>PRIMARY SUBJECT</div>
            <div style={{ display: "flex", gap: "24px", flexWrap: "wrap", marginBottom: "12px" }}>
              <div>
                <div style={{ color: COLORS.textMuted, fontSize: "0.65em", letterSpacing: "1px" }}>ACCOUNT</div>
                <div style={{ color: getRiskColor(evidenceData.account_summary?.risk_level), fontSize: "1.1em", fontWeight: "700", fontFamily: "'IBM Plex Mono', monospace" }}>{evidenceData.account_summary?.account_id}</div>
              </div>
              <div>
                <div style={{ color: COLORS.textMuted, fontSize: "0.65em", letterSpacing: "1px" }}>RISK SCORE</div>
                <div style={{ color: getRiskColor(evidenceData.account_summary?.risk_level), fontSize: "1.8em", fontWeight: "800", fontFamily: "'IBM Plex Mono', monospace", lineHeight: 1 }}>{evidenceData.account_summary?.risk_score?.toFixed(1)}</div>
              </div>
              <div>
                <div style={{ color: COLORS.textMuted, fontSize: "0.65em", letterSpacing: "1px" }}>CLASSIFICATION</div>
                <div style={{ color: COLORS.text, fontSize: "0.9em", fontWeight: "600" }}>{evidenceData.account_summary?.mule_classification}</div>
              </div>
            </div>
            <div style={{ background: COLORS.navyAccent, borderRadius: "4px", padding: "10px 14px" }}>
              <div style={{ color: COLORS.textMuted, fontSize: "0.65em", letterSpacing: "1px", marginBottom: "4px" }}>RECOMMENDED ACTION</div>
              <div style={{ color: COLORS.high, fontWeight: "700", fontSize: "0.85em" }}>{evidenceData.account_summary?.recommended_action}</div>
            </div>
          </div>
          <SectionCard color="#4488FF" title="ML Analysis">
            <div style={{ color: COLORS.textMuted, fontSize: "0.78em", marginBottom: "10px" }}>{evidenceData.ml_analysis?.detection_method}</div>
            <div style={{ display: "flex", gap: "6px", flexWrap: "wrap", marginBottom: "12px" }}>
              {evidenceData.ml_analysis?.behavioral_flags?.map((f, i) => (
                <span key={i} style={{ background: COLORS.navyAccent, border: `1px solid ${COLORS.high}44`, color: COLORS.high, padding: "3px 10px", borderRadius: "3px", fontSize: "0.72em", fontFamily: "'IBM Plex Mono', monospace" }}>{f}</span>
              ))}
            </div>
            <div style={{ background: COLORS.navyAccent, padding: "10px 12px", borderRadius: "4px", color: COLORS.textMuted, fontSize: "0.75em", fontFamily: "'IBM Plex Mono', monospace" }}>
              SHAP · {evidenceData.ml_analysis?.shap_explanation}
            </div>
          </SectionCard>
          <SectionCard color={COLORS.low} title="Regulatory Output">
            <div style={{ display: "flex", gap: "10px", marginBottom: "14px", flexWrap: "wrap" }}>
              <span style={{ background: evidenceData.regulatory_output?.fiu_ind_str_required ? "#00C85318" : COLORS.navyAccent, border: `1px solid ${evidenceData.regulatory_output?.fiu_ind_str_required ? COLORS.low : COLORS.navyBorder}`, color: evidenceData.regulatory_output?.fiu_ind_str_required ? COLORS.low : COLORS.textMuted, padding: "6px 14px", borderRadius: "4px", fontSize: "0.72em", fontFamily: "'IBM Plex Mono', monospace", fontWeight: "600" }}>
                {evidenceData.regulatory_output?.fiu_ind_str_required ? "STR REQUIRED" : "STR NOT REQUIRED"}
              </span>
              <span style={{ background: evidenceData.regulatory_output?.immediate_freeze_required ? "#FF2D2D18" : COLORS.navyAccent, border: `1px solid ${evidenceData.regulatory_output?.immediate_freeze_required ? COLORS.critical : COLORS.navyBorder}`, color: evidenceData.regulatory_output?.immediate_freeze_required ? COLORS.critical : COLORS.textMuted, padding: "6px 14px", borderRadius: "4px", fontSize: "0.72em", fontFamily: "'IBM Plex Mono', monospace", fontWeight: "600" }}>
                {evidenceData.regulatory_output?.immediate_freeze_required ? "IMMEDIATE FREEZE" : "NO FREEZE REQUIRED"}
              </span>
            </div>
            {evidenceData.regulatory_output?.alerts?.map((a, i) => (
              <div key={i} style={{ background: COLORS.navyAccent, border: `1px solid ${COLORS.navyBorder}`, borderRadius: "4px", padding: "10px 12px", marginBottom: "8px" }}>
                <div style={{ color: COLORS.text, fontWeight: "600", fontSize: "0.82em", marginBottom: "4px" }}>{a.body}</div>
                <div style={{ color: COLORS.textMuted, fontSize: "0.75em" }}>{a.action}</div>
                <span style={{ display: "inline-block", marginTop: "6px", background: COLORS.high, color: "#000", padding: "1px 8px", borderRadius: "3px", fontSize: "0.65em", fontFamily: "'IBM Plex Mono', monospace", fontWeight: "800" }}>{a.priority}</span>
              </div>
            ))}
          </SectionCard>
          <SectionCard color={COLORS.gold} title="FIR Summary — Court Ready">
            <pre style={{ color: COLORS.textDim, fontSize: "0.78em", whiteSpace: "pre-wrap", fontFamily: "'IBM Plex Mono', monospace", lineHeight: "1.7", margin: 0 }}>{evidenceData.fir_summary}</pre>
          </SectionCard>
        </div>
      )}
      {!evidenceData && !evidenceLoading && (
        <div style={{ color: COLORS.textMuted, textAlign: "center", marginTop: "80px" }}>
          <div style={{ fontSize: "2.5em", marginBottom: "12px", opacity: 0.3 }}>◻</div>
          <div style={{ fontFamily: "'IBM Plex Mono', monospace", fontSize: "0.82em" }}>Select an account and click EVIDENCE PACKAGE to generate court-ready output</div>
        </div>
      )}
    </div>
  );
}
