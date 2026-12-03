# Epics — app-i18n

## Epic 1 — App language setting and release
**Goal**: Users choose the app language; Portuguese is enabled in one release.
**Specs**: `docs/specs/app-language-setting.md`

**Priority**: High
**Dependencies**: none

---
## Epic 2 — Interface translation
**Goal**: Every main-window area in Portuguese.
**Specs**: `docs/specs/app-interface-translation.md`

**Priority**: High
**Dependencies**: Epic 1 (foundation), Epic 5 (completeness check)

---
## Epic 3 — Native surfaces and notifications
**Goal**: Menus, tray, dialogs, About window and notifications follow the app language.
**Specs**: `docs/specs/app-native-surfaces-translation.md`

**Priority**: High
**Dependencies**: Epic 1 (foundation)

---
## Epic 4 — Regional formats
**Goal**: Dates and numbers follow the computer's regional format; money always in US dollars.
**Specs**: `docs/specs/app-regional-formats.md`

**Priority**: Medium
**Dependencies**: Epic 1 (regional locale from the foundation)

---
## Epic 5 — Translation completeness
**Goal**: Automated checks keep both languages complete.
**Specs**: `docs/specs/app-translation-completeness.md`

**Priority**: High
**Dependencies**: Epic 1 (catalog)
