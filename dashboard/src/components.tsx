import Chip from "@mui/material/Chip";
import Paper from "@mui/material/Paper";
import Typography from "@mui/material/Typography";
import type { ReactNode } from "react";
import type { ClaimState, Decision } from "./api";
import { decisionColor, stateColor } from "./theme";

export function StateChip({ state }: Readonly<{ state: ClaimState }>) {
  const { bg, fg, label } = stateColor[state];
  return <Chip size="small" label={label} sx={{ bgcolor: bg, color: fg }} />;
}

export function DecisionChip({ decision }: Readonly<{ decision: Decision }>) {
  const { bg, fg, label } = decisionColor[decision];
  return <Chip label={label} sx={{ bgcolor: bg, color: fg }} />;
}

export function Panel({
  title,
  children,
}: Readonly<{
  title?: string;
  children: ReactNode;
}>) {
  return (
    <Paper component="section" sx={{ p: 3 }}>
      {title && (
        <Typography variant="h2" sx={{ mb: 2 }}>
          {title}
        </Typography>
      )}
      {children}
    </Paper>
  );
}
