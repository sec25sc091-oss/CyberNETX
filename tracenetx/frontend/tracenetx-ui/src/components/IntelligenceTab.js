import React from "react";
import { COLORS, SectionCard, RiskBadge, DataRow } from "./uiPrimitives";

export default function IntelligenceTab({ intelLoading, intelData }) {
  return (
    <div style={{ flex: 1, overflowY: "auto", padding: "24px", background: COLORS.navy }}>
      <div style={{ marginBottom: "24px" }}>
        <div style={{ color: COLORS.gold, fontFamily: "'IBM Plex Mono', monospace", fontSize: "0.7em", letterSpacing: "2px", marginBottom: "4px" }}>INVESTIGATE LAYER</div>
        <h2 style={{ color: COLORS.text, fontSize: "1.3em", fontWeight: "700", margin: 0 }}>Graph Intelligence</h2>
        <p style={{ color: COLORS.textMuted, fontSize: "0.8em", margin: "6px 0 0" }}>Community detection · Convergence analysis · Hawala mapping · Crypto monitoring</p>
      </div>
      {intelLoading && <div className="loading" role="status" aria-live="polite">Running graph intelligence...</div>}
      {intelData && (
        <div style={{ display: "flex", flexDirection: "column" }}>
          <SectionCard color="#4488FF" title="Community Detection — Mule Clusters" subtitle={intelData.community_detection?.analysis}>
            {intelData.community_detection?.clusters?.map((c, i) => (
              <div key={i} style={{ background: COLORS.navyAccent, border: `1px solid ${COLORS.navyBorder}`, borderRadius: "4px", padding: "12px 14px", marginBottom: "8px" }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "6px" }}>
                  <span style={{ color: COLORS.text, fontWeight: "700", fontFamily: "'IBM Plex Mono', monospace", fontSize: "0.85em" }}>{c.coordinator}</span>
                  <RiskBadge level={c.threat_level} />
                </div>
                <div style={{ color: COLORS.textMuted, fontSize: "0.75em", fontFamily: "'IBM Plex Mono', monospace" }}>
                  {c.mule_accounts.join(" → ")} · {c.inbound_count} inbound
                </div>
              </div>
            ))}
          </SectionCard>

          <SectionCard color="#A855F7" title="Convergence Analysis — Lieutenant Nodes" subtitle={intelData.convergence_analysis?.analysis}>
            {intelData.convergence_analysis?.potential_lieutenants?.map((l, i) => (
              <div key={i} style={{ background: COLORS.navyAccent, border: `1px solid ${COLORS.navyBorder}`, borderRadius: "4px", padding: "12px 14px", marginBottom: "8px", display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                <div>
                  <div style={{ color: COLORS.text, fontWeight: "700", fontFamily: "'IBM Plex Mono', monospace", fontSize: "0.85em" }}>{l.account}</div>
                  <div style={{ color: COLORS.textMuted, fontSize: "0.72em", marginTop: "2px" }}>{l.threat}</div>
                </div>
                <div style={{ textAlign: "right" }}>
                  <div style={{ color: "#A855F7", fontFamily: "'IBM Plex Mono', monospace", fontSize: "1.2em", fontWeight: "800" }}>{l.source_count}</div>
                  <div style={{ color: COLORS.textMuted, fontSize: "0.65em", letterSpacing: "1px" }}>SOURCE CHAINS</div>
                </div>
              </div>
            ))}
          </SectionCard>

          <SectionCard color={COLORS.high} title="Coordination Detection — Synchronized Bursts" subtitle={intelData.coordination_detection?.analysis}>
            {intelData.coordination_detection?.coordinated_bursts?.map((b, i) => (
              <div key={i} style={{ background: COLORS.navyAccent, border: `1px solid ${COLORS.navyBorder}`, borderLeft: `2px solid ${COLORS.high}`, borderRadius: "4px", padding: "12px 14px", marginBottom: "8px" }}>
                <div style={{ color: COLORS.high, fontWeight: "700", fontSize: "0.78em", fontFamily: "'IBM Plex Mono', monospace", marginBottom: "6px" }}>{b.alert}</div>
                <DataRow label="WINDOW" value={`${b.window_start?.slice(0, 16)} → ${b.window_end?.slice(0, 16)}`} />
                <DataRow label="TRANSACTIONS" value={b.transaction_count} color={COLORS.gold} />
                <DataRow label="AMOUNT" value={`₹${(b.total_amount / 100000).toFixed(1)}L`} color={COLORS.gold} />
                <div style={{ color: COLORS.textMuted, fontSize: "0.72em", fontFamily: "'IBM Plex Mono', monospace", marginTop: "6px" }}>
                  {b.accounts_involved?.join(", ")}
                </div>
              </div>
            ))}
          </SectionCard>

          <SectionCard color={COLORS.low} title="Identity Fusion — Shared Identifiers" subtitle={intelData.identity_fusion?.analysis} empty={!intelData.identity_fusion?.identity_links?.length}>
            {intelData.identity_fusion?.identity_links?.map((l, i) => (
              <div key={i} style={{ background: COLORS.navyAccent, border: `1px solid ${COLORS.navyBorder}`, borderRadius: "4px", padding: "12px 14px", marginBottom: "8px" }}>
                <div style={{ color: COLORS.text, fontWeight: "700", fontFamily: "'IBM Plex Mono', monospace", fontSize: "0.85em", marginBottom: "6px" }}>{l.account1} ↔ {l.account2}</div>
                <DataRow label="SHARED IP" value={l.shared_ip} />
                <DataRow label="CITY" value={l.city} />
                <div style={{ color: COLORS.high, fontSize: "0.72em", marginTop: "6px" }}>{l.alert}</div>
              </div>
            ))}
          </SectionCard>

          <SectionCard color="#F472B6" title="Hawala Broker Detection" subtitle={intelData.hawala_detection?.analysis}>
            {intelData.hawala_detection?.brokers?.map((b, i) => (
              <div key={i} style={{ background: COLORS.navyAccent, border: `1px solid ${COLORS.navyBorder}`, borderRadius: "4px", padding: "12px 14px", marginBottom: "8px" }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "8px" }}>
                  <span style={{ color: COLORS.text, fontWeight: "700", fontFamily: "'IBM Plex Mono', monospace", fontSize: "0.85em" }}>{b.account}</span>
                  <RiskBadge level={b.severity} />
                </div>
                <DataRow label="SENDERS" value={b.unique_senders} />
                <DataRow label="RECEIVERS" value={b.unique_receivers} />
                <DataRow label="FORWARDING" value={`${(b.forwarding_ratio * 100).toFixed(0)}%`} color={COLORS.critical} />
                <DataRow label="INFLOW" value={`₹${(b.total_inflow / 100000).toFixed(1)}L`} color={COLORS.gold} />
                <DataRow label="OUTFLOW" value={`₹${(b.total_outflow / 100000).toFixed(1)}L`} color={COLORS.gold} />
                <div style={{ color: "#F472B6", fontSize: "0.72em", marginTop: "8px", fontStyle: "italic" }}>{b.threat}</div>
              </div>
            ))}
          </SectionCard>

          <SectionCard color="#22D3EE" title="Shell Company Detection" subtitle={intelData.shell_company_detection?.analysis}>
            {intelData.shell_company_detection?.shells?.map((s, i) => (
              <div key={i} style={{ background: COLORS.navyAccent, border: `1px solid ${COLORS.navyBorder}`, borderRadius: "4px", padding: "12px 14px", marginBottom: "8px" }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "8px" }}>
                  <span style={{ color: COLORS.text, fontWeight: "700", fontFamily: "'IBM Plex Mono', monospace", fontSize: "0.85em" }}>{s.account}</span>
                  <RiskBadge level={s.severity} />
                </div>
                <DataRow label="TRANSACTIONS" value={s.transaction_count} />
                <DataRow label="ROUND AMOUNT %" value={`${s.round_amount_percentage}%`} />
                <DataRow label="SENDERS" value={s.unique_senders} />
                <DataRow label="TOTAL RECEIVED" value={`₹${(s.total_received / 100000).toFixed(1)}L`} color={COLORS.gold} />
                <div style={{ color: "#22D3EE", fontSize: "0.72em", marginTop: "8px", fontStyle: "italic" }}>{s.threat}</div>
              </div>
            ))}
          </SectionCard>

          <SectionCard color={COLORS.medium} title="Crypto Gateway Monitoring" subtitle={intelData.crypto_monitoring?.analysis}>
            <div style={{ color: COLORS.textMuted, fontSize: "0.7em", fontFamily: "'IBM Plex Mono', monospace", marginBottom: "12px", lineHeight: 1.6 }}>
              MONITORED: {intelData.crypto_monitoring?.monitored_exchanges?.join(" · ")}
            </div>
            {intelData.crypto_monitoring?.alerts?.map((a, i) => (
              <div key={i} style={{ background: COLORS.navyAccent, border: `1px solid ${COLORS.navyBorder}`, borderLeft: `2px solid ${COLORS.critical}`, borderRadius: "4px", padding: "12px 14px", marginBottom: "8px" }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "8px" }}>
                  <span style={{ color: COLORS.text, fontWeight: "700", fontFamily: "'IBM Plex Mono', monospace", fontSize: "0.85em" }}>{a.sender} → {a.destination}</span>
                  <RiskBadge level={a.severity} />
                </div>
                <DataRow label="EXCHANGE" value={a.exchange} />
                <DataRow label="AMOUNT" value={`₹${(a.amount / 1000).toFixed(0)}K`} color={COLORS.gold} />
                <DataRow label="CITY" value={a.city} />
                <div style={{ color: COLORS.critical, fontSize: "0.72em", marginTop: "6px" }}>{a.alert}</div>
                <div style={{ color: COLORS.high, fontSize: "0.7em", fontStyle: "italic", marginTop: "2px" }}>{a.action}</div>
              </div>
            ))}
          </SectionCard>

          {intelData.batch_recruitment?.recruitment_batches?.length > 0 && (
            <SectionCard color={COLORS.low} title="Batch Recruitment Detection" subtitle={intelData.batch_recruitment?.analysis}>
              {intelData.batch_recruitment?.recruitment_batches?.map((b, i) => (
                <div key={i} style={{ background: COLORS.navyAccent, border: `1px solid ${COLORS.navyBorder}`, borderRadius: "4px", padding: "12px 14px", marginBottom: "8px" }}>
                  <div style={{ color: COLORS.text, fontWeight: "700", fontFamily: "'IBM Plex Mono', monospace", fontSize: "0.82em", marginBottom: "6px" }}>{b.alert}</div>
                  <DataRow label="CITY" value={b.city} />
                  <DataRow label="SHARED IP" value={b.shared_ip} />
                  <div style={{ color: COLORS.textMuted, fontSize: "0.72em", fontFamily: "'IBM Plex Mono', monospace", marginTop: "6px" }}>{b.accounts?.join(", ")}</div>
                </div>
              ))}
            </SectionCard>
          )}
        </div>
      )}
    </div>
  );
}
