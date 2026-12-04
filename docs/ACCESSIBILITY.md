# Accessibility Compliance — CyberNetX Investigator Workbench (`tracenetx-ui`)

**Standard Targeted:** WCAG 2.1 Level AA  
**Scope:** `tracenetx/frontend/tracenetx-ui/` (React Investigator Workbench, Spider Map `<canvas>`, Recharts visualizations, and alert/disposition workflows)

---

## 1. Accessibility Architecture & Implemented Controls

Financial fraud investigators rely on rapid triage under high cognitive load. `tracenetx-ui` is engineered to be fully navigable by keyboard and assistive technologies without sacrificing visual clarity.

| WCAG 2.1 AA Criterion | Control Implemented in `tracenetx-ui` | Primary Files |
| :--- | :--- | :--- |
| **1.1.1 Non-text Content (A)** | The interactive HTML5 `<canvas>` Spider Map includes `role="img"`, a dynamic `aria-label` summarizing node/edge counts and suspected dealer, and an accessible structured text/table fallback listing the exact mule-chain hops, amounts, and timestamps. | `src/components/SpiderMap.js` |
| **1.3.1 Info & Relationships (A)** | Semantic HTML5 landmarks (`<header>`, `<nav aria-label="Primary navigation">`, `<main id="main-content">`, `<footer>`), proper heading hierarchy (`<h1>` → `<h2>` → `<h3>`), and explicit `<label htmlFor="...">` bindings on all filter and search inputs. | `public/index.html`, `src/App.js`, `src/Dashboard.js` |
| **1.4.3 Contrast (Minimum) (AA)** | Text, risk badges (`ALLOW`, `VERIFY`, `HOLD`), and status banners maintain a minimum `4.5:1` contrast ratio for normal text and `3:1` for large text/UI components. Risk states pair color with explicit text labels and icons (never color alone). | `src/index.css`, `src/Dashboard.js` |
| **2.1.1 Keyboard (A)** | All interactive controls—alert queue items, filter tabs, evidence export buttons, and disposition actions (`Confirm Fraud`, `False Positive`, `Escalate`)—are reachable and operable via `Tab`, `Shift+Tab`, `Enter`, and `Space`. | `src/Dashboard.js`, `src/App.js` |
| **2.4.1 Bypass Blocks (A)** | A visible-on-focus **"Skip to main content"** link (`<a href="#main-content" class="skip-link">`) is placed as the first focusable element in the document. | `public/index.html`, `src/App.js` |
| **2.4.7 Focus Visible (AA)** | Global `:focus-visible` CSS rules render a high-contrast `2px` outline with offset on all interactive buttons, links, and form inputs. | `src/index.css` |
| **3.1.1 Language of Page (A)** | Root document declares `<html lang="en">` and a descriptive `<title>`. | `public/index.html` |
| **4.1.2 Name, Role, Value (A)** | All icon-only buttons, filter toggles, and chart containers include descriptive `aria-label` attributes; `100% Verified` evidence badges and disposition states expose clear accessible names. | `src/Dashboard.js`, `src/components/SpiderMap.js` |
| **4.1.3 Status Messages (AA)** | Live API feedback banners (e.g., `"Disposition recorded: TRUE_FRAUD"`, `"Evidence 100% Verified"`, and real-time `HOLD` alerts) use `role="status"` and `aria-live="polite"` so screen readers announce updates without stealing focus. | `src/Dashboard.js` |

---

## 2. Keyboard Navigation Map

| Key Combination | Action in Investigator Workbench |
| :--- | :--- |
| `Tab` / `Shift + Tab` | Move focus sequentially through Skip Link → Navigation → Alert Queue → Case Details → Disposition Action Bar |
| `Enter` / `Space` | Activate focused alert row, expand TreeSHAP breakdown, export verified STR/FIR, or submit disposition feedback |
| `Escape` | Close open modals, evidence preview drawers, or filter dropdowns and return focus to the triggering element |

---

## 3. Screen-Reader Alternative for the Spider Map (`<canvas>`)

Because HTML5 `<canvas>` pixels are opaque to screen readers, `SpiderMap.js` pairs the visual graph with an accessible summary region:
- **Canvas Attributes:** `role="img"` and `aria-label="Transaction flow Spider Map showing {N} accounts and {M} transfers converging on suspected dealer {dealer_id}"`.
- **Structured Text Fallback:** Renders a visually toggleable / screen-reader-accessible list of the active bounded temporal chain (`Hop 1 -> Hop 2 -> ... -> Dealer`) with `tx_id`, `amount`, and `timestamp` so non-visual users can inspect the exact same evidence trail.

---

## 4. Verification Checklist

Before every release to `main`, verify:
1. **Build Check:** `cd tracenetx/frontend/tracenetx-ui && npm run build` completes with zero accessibility/JSX warnings.
2. **Keyboard-Only Smoke Test:** Tab from top to bottom of the Investigator Workbench without a mouse; confirm the skip link appears on focus and every action button is reachable.
3. **Landmark & Label Audit:** Confirm `<html lang="en">`, `<main id="main-content">`, `aria-live="polite"`, and `SpiderMap` text fallback are present in the rendered DOM.