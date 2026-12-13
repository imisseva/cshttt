---
name: Ling IELTS Design System
description: Calm 75/20/5 light-sky and navy workspace uniting Admin, Teacher, Student, and Parent surfaces with soft sky gradients and restrained #3978D5 primary focus.
colors:
  canvas-sky-white: "#F8FAFF"
  sidebar-mist: "#F0F5FF"
  hero-sky: "#DCEBFF"
  hero-grad-start: "#E5F0FF"
  hero-grad-end: "#C9E0FF"
  primary-blue: "#3978D5"
  primary-blue-hover: "#2B64B8"
  on-primary: "#FFFFFF"
  hover-sky: "#E8F1FF"
  prompt-hover: "#F0F6FF"
  surface-white: "#FFFFFF"
  surface-subtle: "#F4F7FC"
  border-slate-blue: "#E3EAF5"
  border-strong: "#CBD6E8"
  ink-navy: "#172B4D"
  ink-slate: "#71809A"
  status-info: "#2557A7"
  status-info-bg: "#E8F1FF"
  status-success: "#166534"
  status-success-bg: "#E4F6EC"
  status-warning: "#92400E"
  status-warning-bg: "#FEF5DB"
  status-danger: "#B91C1C"
  status-danger-bg: "#FEE2E2"
typography:
  display:
    fontFamily: "LinG Inter, Inter, Segoe UI, system-ui, sans-serif"
    fontSize: "2.5rem"
    fontWeight: 650
    lineHeight: 1.15
    letterSpacing: "-0.03em"
  headline:
    fontFamily: "LinG Inter, Inter, Segoe UI, system-ui, sans-serif"
    fontSize: "1.75rem"
    fontWeight: 600
    lineHeight: 1.2
    letterSpacing: "-0.02em"
  title:
    fontFamily: "LinG Inter, Inter, Segoe UI, system-ui, sans-serif"
    fontSize: "1.1875rem"
    fontWeight: 600
    lineHeight: 1.3
    letterSpacing: "-0.015em"
  body:
    fontFamily: "LinG Inter, Inter, Segoe UI, system-ui, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 400
    lineHeight: 1.55
    letterSpacing: "0em"
  label:
    fontFamily: "LinG Inter, Inter, Segoe UI, system-ui, sans-serif"
    fontSize: "0.75rem"
    fontWeight: 600
    lineHeight: 1.4
    letterSpacing: "0em"
rounded:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "22px"
  dialog: "24px"
  pill: "999px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "20px"
  2xl: "24px"
  3xl: "32px"
  4xl: "48px"
components:
  button-primary:
    backgroundColor: "{colors.primary-blue}"
    textColor: "{colors.on-primary}"
    typography: "{typography.label}"
    rounded: "{rounded.pill}"
    padding: "10px 18px"
  button-primary-hover:
    backgroundColor: "{colors.primary-blue-hover}"
    textColor: "{colors.on-primary}"
  button-secondary:
    backgroundColor: "{colors.surface-white}"
    textColor: "{colors.ink-navy}"
    typography: "{typography.label}"
    rounded: "{rounded.pill}"
    padding: "8px 16px"
  card-surface:
    backgroundColor: "{colors.surface-white}"
    textColor: "{colors.ink-navy}"
    rounded: "{rounded.xl}"
    padding: "24px"
  input-control:
    backgroundColor: "{colors.surface-white}"
    textColor: "{colors.ink-navy}"
    rounded: "{rounded.md}"
    height: "38px"
    padding: "8px 12px"
  nav-item-active:
    backgroundColor: "{colors.hero-sky}"
    textColor: "{colors.ink-navy}"
    rounded: "{rounded.md}"
    padding: "9px 12px"
---

# Design System: Ling IELTS

## Overview

**Creative North Star: "The Bright Study Sanctuary"**

Ling IELTS is a role-scoped academic operations and learning workspace running on Frappe/ERPNext Education. Its visual grammar follows a strict **75 / 20 / 5 proportion**: 75% crisp white cards (`#FFFFFF`) and airy blue-white canvas (`#F8FAFF`), 20% soft sky-blue orientation surfaces (`#F0F5FF` sidebar, `#DCEBFF` active states, `#E5F0FF → #C9E0FF` hero gradient), and 5% gentle primary blue (`#3978D5`) reserved strictly for primary action buttons and focal indicators.

One token contract (`public/css/design_tokens.css` and `public/css/shared_components.css`) governs four user roles so Desk, Portal, AI Assistant, and Learning Hub share one calm study atmosphere:
- **Admin (Quản lý — Desk)**: Operational overview prioritized around enrollments, active classes, pending approvals, and schedule governance.
- **Teacher (Giáo viên — Desk)**: Daily teaching flow prioritized around today's sessions, one-click attendance (`Student Attendance Tool`), IELTS grading, and availability.
- **Student (Học viên — Portal)**: Study companion centered on the next class/Google Meet link, calendar, attendance & IELTS results, leave requests, AI assistant, and learning plans.
- **Parent (Phụ huynh — Portal)**: Calm guardian oversight mode centered on child switching, attendance & monthly reports, and VNPay tuition settlement.

## Colors

### Primary (5% Accent)
- **Primary Blue** (`#3978D5`): Primary CTAs (`+ Cuộc trò chuyện mới`, `Gửi`, `Thanh toán ngay`, `Điểm danh lớp`, Frappe `.btn-primary`), active chart day bar, and focus rings. Paired with white (`#FFFFFF`) text; hover shifts to `#2B64B8`.

### Secondary (20% Soft Sky)
- **Hero Sky Gradient** (`#E5F0FF → #C9E0FF` / `#DCEBFF`): Hero banners on AI Assistant and Desk (`ling-hero`), active sidebar items, and subtle icon pills. Text inside Hero stays **Ink Navy** (`#172B4D`).
- **Sidebar Mist** (`#F0F5FF`): Calm sidebar backdrop across Desk, Portal, and AI Assistant.
- **Hover Sky** (`#E8F1FF` / `#F0F6FF`): Gentle hover state for rows, sidebar links, and Suggested Question cards.

### Neutral (75% Light Canvas & Cards)
- **Canvas Sky White** (`#F8FAFF`): Page backdrop (`--ds-bg`).
- **Surface White** (`#FFFFFF`): Cards, Suggested Question cards, composer input, dialogs, and tables (`--ds-surface`).
- **Border Slate Blue** (`#E3EAF5`): Quiet `1px` hairlines around cards, sidebars, inputs, and table rows (`--ds-line`).
- **Ink Navy** (`#172B4D`): Primary headings, body copy, and sidebar icons/labels (`--ds-ink`).
- **Ink Slate** (`#71809A`): Secondary labels, timestamps, placeholders, and helper text (`--ds-muted`).

### Named Rules
**The 75 / 20 / 5 Balance Rule.** At least 75% of every viewport remains white (`#FFFFFF`) and `#F8FAFF`; 20% uses soft sky tints (`#F0F5FF`, `#DCEBFF`, `#E5F0FF → #C9E0FF`); saturated `#3978D5` is capped at ~5% for primary buttons and active focal points.

**The Quiet Chrome Rule.** Hero banners use `#E5F0FF → #C9E0FF` with Navy `#172B4D` typography and subtle sky-blue vector geometry (graduation cap / gentle waves) instead of heavy saturated blue fills.

## Typography

**Display & Body Font:** `LinG Inter` (self-hosted Frappe Inter Variable WOFF2) with `Inter, "Segoe UI", system-ui, sans-serif` fallback and `tabular-nums` on schedules, counts, scores, and VND amounts.

### Hierarchy
- **Display** (`650`, `36–40px`, line-height `1.15`, tracking `-0.03em`): Desk `<h1>` and hero headlines.
- **Headline** (`600`, `28px`, line-height `1.2`, tracking `-0.02em`): Section titles.
- **Title** (`600`, `18–20px`, line-height `1.3`, tracking `-0.015em`): Card titles, dialog headers, and Portal `<h1>`.
- **Body** (`400–500`, `14px`, line-height `1.55`, tracking `0`): Primary readable content and inputs (`16px` on mobile).
- **Label** (`550–600`, `12px`, line-height `1.4`, tracking `0`): Minimum readable floor for Vietnamese text, badges, and timestamps.

### Named Rules
**The 12px Vietnamese Diacritic Floor.** No user-facing text, badge, status pill, or caption drops below `12px`.

**The Sentence-Case Rule.** Headers, kickers, and table columns use natural Vietnamese sentence case without uppercase all-caps tracking.

## Layout

- **Grid & Rhythm**: `4px` spacing scale (`4, 8, 12, 16, 20, 24, 28, 32, 48px`).
- **Desk & Portal**: Fixed `256px` `#F0F5FF` sidebar paired with fluid `#F8FAFF` workspace (`max-width: 1560px` on Desk, `1440px` on Portal).
- **Full-Pane Embedded Tabs**: When `Trợ lý AI`, `Thư viện học tập`, `Báo cáo hằng tháng`, or `Kế hoạch cá nhân` opens inside Portal, Portal hides `.page-header` and expands `.portal-embed-frame` borderless across the full right pane (`100dvh`), while the embedded page hides its own `<header>`.

## Elevation & Depth

Flat-by-default with `1px solid #E3EAF5` hairlines, subtle resting lift (`0 2px 8px rgba(23,43,77,0.04)`), and soft blue focus rings (`0 0 0 3px rgba(57,120,213,0.16)`).

## Shapes

- **Cards & Panels**: `22px` outer radius (`--ds-radius-22`) with `20–24px` padding.
- **Dialogs**: `24px` radius (`--ds-radius-24`), bounded inside viewport.
- **Inputs & Nav Items**: `12px` radius (`--ds-radius-12`); Composer uses `18px` radius.
- **Action Buttons & Pills**: `999px` pill radius (`--ds-radius-999`).

## Components

- **Primary Buttons**: `#3978D5` fill with `#FFFFFF` text (`#2B64B8` hover).
- **Suggested Question Cards (AI Chat)**: `#FFFFFF` card, `1px solid #E3EAF5` border, `#F0F6FF` hover, and a `#E8F1FF` circle holding the `#3978D5` arrow icon.
- **Dialogs**: Strictly native `<dialog>` elements with inline `role="alert"` validation—never `window.alert()`, `window.confirm()`, or `window.prompt()`.

## Do's and Don'ts

### Do:
- **Do** honor the 75% white/light, 20% soft sky, 5% `#3978D5` primary ratio across Desk, Portal, AI Chat, and Learning Hub.
- **Do** keep hero headlines and sidebar icons/labels in Navy `#172B4D` on light sky surfaces (`#E5F0FF → #C9E0FF`, `#F0F5FF`, `#DCEBFF`).
- **Do** hide Portal `.page-header` and outer frame borders on embedded workspace tabs.
- **Do** maintain ≥12px Vietnamese typography, `tabular-nums`, and role-tailored copy for Admin, Teacher, Student, and Parent.

### Don't:
- **Don't** flood hero banners or entire panels with dark cobalt/saturated fills.
- **Don't** render `window.alert()`, `window.confirm()`, or `window.prompt()` anywhere.
- **Don't** show double headers or boxed padding around Portal embedded tabs.
- **Don't** fabricate metrics when permissions are absent.
