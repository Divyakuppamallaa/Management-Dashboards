# HireFlow Phase 2 - Shared UI Components

## Overview

This directory contains reusable React UI components for
HireFlow CRM, ATS and Candidate screens.

The objective is to maintain consistent UI design, reduce
duplicate code and improve accessibility and responsiveness.

## Folder Structure

- FilterBar.jsx
- StatusBadge.jsx
- Pagination.jsx
- LoadingState.jsx
- EmptyState.jsx
- ErrorState.jsx
- shared.css
- index.js
- README.md

## Importing Components

```jsx
import {
  FilterBar,
  StatusBadge,
  Pagination,
  LoadingState,
  EmptyState,
  ErrorState
} from "../components/shared";
```

Adjust the relative import path based on your file location.

## 1. FilterBar

Reusable search, dropdown filters and clear filter controls.

```jsx
<FilterBar
  search={search}
  onSearchChange={setSearch}
  searchLabel="Search records"
  searchPlaceholder="Search..."
  filters={[
    {
      name: "status",
      label: "Status",
      value: status,
      onChange: setStatus,
      options: [
        { value: "", label: "All statuses" },
        { value: "Active", label: "Active" },
        { value: "Rejected", label: "Rejected" }
      ]
    }
  ]}
  onClear={() => {
    setSearch("");
    setStatus("");
    setPage(1);
  }}
/>
```

Supported properties:

- search
- onSearchChange
- searchLabel
- searchPlaceholder
- searchMaxLength
- filters
- onClear
- disabled
- children

Additional controls can be supplied through children.
Reset pagination when search or filter values change.

## 2. StatusBadge

Displays consistent status labels and colors.

```jsx
<StatusBadge value="Active" />
<StatusBadge value="Pending Approval" />
<StatusBadge value="Rejected" />
<StatusBadge value="Interview" tone="blue" />
```

Supported properties:

- value
- tone

Available tones:

- green
- blue
- amber
- red
- violet
- neutral

Unknown statuses use the neutral tone by default.
Always retain meaningful status text.

## 3. Pagination

Reusable pagination with previous, next and optional
numbered page controls.

```jsx
<Pagination
  page={page}
  totalPages={10}
  onPageChange={setPage}
  label="Record pages"
/>
```

Numbered pagination:

```jsx
<Pagination
  page={page}
  totalPages={10}
  onPageChange={setPage}
  numbered
  total={200}
  pageSize={20}
  itemLabel="records"
/>
```

Supported properties:

- page
- totalPages
- onPageChange
- disabled
- showSinglePage
- label
- numbered
- total
- pageSize
- pages
- itemLabel

Pagination is hidden for a single page by default.

## 4. LoadingState

Displays a consistent loading indicator.

```jsx
<LoadingState message="Loading records..." />

<LoadingState
  message="Loading candidates..."
  compact
/>
```

Supported properties:

- message
- description
- compact

## 5. EmptyState

Displays a message when no records are available.

```jsx
<EmptyState
  title="No records found"
  description="Try adjusting your filters."
/>
```

Optional action:

```jsx
<EmptyState
  title="No candidates found"
  actionLabel="Add candidate"
  onAction={openCandidateForm}
/>
```

Supported properties:

- title
- description
- icon
- actionLabel
- onAction
- compact

## 6. ErrorState

Displays errors with an optional retry action.

```jsx
<ErrorState
  title="Unable to load records"
  message="Please try again."
  onRetry={reload}
/>
```

Supported properties:

- title
- message
- onRetry
- retryLabel
- disabled
- compact

Only provide onRetry when a valid retry handler exists.

## Integration Example

```jsx
{source.loading ? (
  <LoadingState message="Loading records..." />
) : source.error ? (
  <ErrorState
    title="Unable to load records"
    message={source.error.message}
    onRetry={source.reload}
  />
) : !source.data?.items?.length ? (
  <EmptyState title="No matching records" />
) : (
  <RecordTable rows={source.data.items} />
)}
```

This is an illustrative example. Adapt the data structure,
table component and retry handler to the consuming screen.

## Accessibility

- Native input, select and button elements.
- Accessible input labels.
- Visible keyboard focus styles.
- Disabled pagination boundary controls.
- Current-page accessibility attributes.
- Loading and empty state status announcements.
- Error alert announcements.
- Decorative icons hidden from assistive technology.
- Reduced-motion support for loading indicators.

## Responsive Design

Shared styles are maintained in shared.css.

Filter controls support flexible wrapping and vertical
stacking on smaller screens.

CRM Leads visual layouts reviewed:

- Desktop browser layout
- Tablet: 768 x 1024
- Mobile: 390 x 844

## Integration Coverage

FilterBar is integrated into:

- CRM RecordDashboard
- ATS Records
- ATS Screening
- Interviewer Interviews
- Candidate Applications
- Candidate Careers

Other shared components are reused across CRM, ATS
and Candidate screens.

## Development Guidelines

- Reuse shared components instead of duplicating UI.
- Preserve existing API and business logic.
- Keep shared styling inside shared.css.
- Use meaningful labels and messages.
- Verify keyboard navigation and responsive layouts.
- Do not remove existing validation or retry behavior.

## Validation Commands

```powershell
npm.cmd run build
npm.cmd run lint
```

## Validation Status

- Six reusable components implemented.
- Shared exports configured.
- Six FilterBar integrations implemented.
- Production build passed.
- Lint passed with zero warnings and errors.
- Accessibility source attributes reviewed.
- CRM Leads desktop, tablet and mobile visuals reviewed.

Outstanding runtime validation:

- Complete keyboard navigation checks.
- Screen reader announcements.
- Multi-page pagination.
- Loading state transitions.
- Error and retry behavior.
- Responsive checks on remaining screens.

## Maintainer

Shailesh Bidave

Assigned responsibility: Shared UI Components

Project: HireFlow Phase 2
