---
trigger: always_on
description: Editorial design standard and 11 house rules for Sponsorship Scout Streamlit UI and web assets.
---

# Sponsorship Scout Design Standard & House Rules

Order of authority: **the person's brief > the 11 house rules > the design principles > the finish defaults.**

## Brand Direction (Sponsorship Scout)
- **One-line definition of quality:** Reads like a trusted British public-record gazette and lets an international applicant verify sponsorship, check salary eligibility, and tailor an application one-handed on a commuter train.
- **Fonts:** `Newsreader` (headings), `IBM Plex Sans` (body & controls, `tabular-nums`), `IBM Plex Mono` (SOC codes & GBP figures). Never use banned grotesque/template fonts.
- **Cool Palette (all WCAG 2.2 AA verified):**
  - `--bg: #f4f6f9` / `--surface: #ffffff` / `--surface-alt: #e9eef5`
  - `--text: #0d1b2a` (17.3:1 on white) / `--text-muted: #3b4d63` (8.4:1 on white)
  - `--line: #cfd8e3` / `--accent: #0b4f6c` (8.7:1 with white — primary action & ledger highlight only) / `--accent-hover: #083c52`
  - `--verified: #046c4e` (6.19:1 with white) / `--verified-bg: #e6f4ef` / `--verified-text: #03543f` (8.6:1)
  - `--caution-bg: #e6f0f8` / `--caution-text: #103b5c` (10.2:1)
  - `--danger: #9f1239` (8.1:1 with white) / `--danger-bg: #fdf2f4` / `--danger-text: #881337` (9.4:1)
  - Never use warm amber/beige/cream/terracotta or purple-to-blue gradients.

## The 11 House Rules
1. No pills with middots (`·` / `•`).
2. No eyebrow text (small uppercase labels above headings).
3. Creative in-text highlighting tied to the brand idea (register-ledger monospace annotation).
4. No thick vertical borders (`border-left: 3–6px`) on cards, alerts, or notes.
5. Avoid unnecessary horizontal lines; separate with space, type scale, and flat background shifts.
6. No common or grotesque fonts (Inter, Roboto, Poppins, Montserrat, Open Sans, Lato, Archivo, DM Sans, Manrope, Plus Jakarta Sans, Space Grotesk, Geist, Funnel, Instrument Serif, Playfair Display, Fraunces).
7. Cool palettes passing WCAG 2.2 AA (4.5:1 body, 3:1 large & UI controls).
8. No gradients anywhere.
9. Subtle animation only (150–400ms, <=16px, opacity/transform, always respect `prefers-reduced-motion: reduce`).
10. No decorative numbering (`01 / 02 / 03`).
11. Restrained primary colour (`--accent` marks the one action that matters).

## Tells to Avoid
- No emoji used as UI icons or sparkle ✨ icons.
- No hype copy, no em-dash-stitched sentences, no "Oops"/"Click here"/"Submit".
- Minimum 44x44px mobile tap targets, visible `:focus-visible` rings, no horizontal scroll at 390px.
