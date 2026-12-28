import { createTheme } from "@mui/material/styles";
import type { ClaimState, Decision, TodoStatus } from "./api";

export const brand = {
  seaGreen: "#06D6A0",
  marigold: "#FFC145",
  coral: "#F78C6B",
  cerulean: "#118AB2",
  raspberry: "#EF476F",
  midnight: "#073B4C",
  seaMist: "#CDD8DB",
};

const fontBody = '"Instrument Sans", system-ui, sans-serif';
export const fontAccent = '"Instrument Serif", Georgia, serif';
export const fontMono = '"JetBrains Mono", ui-monospace, monospace';

export const theme = createTheme({
  cssVariables: { colorSchemeSelector: "media" },
  colorSchemes: {
    light: {
      palette: {
        primary: {
          main: brand.seaGreen,
          dark: "#04946E",
          contrastText: brand.midnight,
        },
        secondary: {
          main: brand.marigold,
          dark: "#A87400",
          contrastText: brand.midnight,
        },
        info: { main: brand.cerulean, contrastText: "#FFFFFF" },
        error: { main: brand.raspberry, contrastText: "#FFFFFF" },
        warning: { main: brand.coral, contrastText: brand.midnight },
        success: { main: brand.seaGreen, contrastText: brand.midnight },
        background: { default: "#F0F4F5", paper: "#FFFFFF" },
        text: { primary: brand.midnight, secondary: "#3D6573" },
      },
    },
    dark: {
      palette: {
        primary: {
          main: brand.seaGreen,
          light: "#6BEBC9",
          contrastText: brand.midnight,
        },
        secondary: {
          main: brand.marigold,
          light: "#FFDA8F",
          contrastText: brand.midnight,
        },
        info: { main: "#4FB8DC", contrastText: brand.midnight },
        error: { main: brand.raspberry, contrastText: "#FFFFFF" },
        warning: { main: brand.coral, contrastText: brand.midnight },
        success: { main: brand.seaGreen, contrastText: brand.midnight },
        background: { default: "#04232E", paper: "#000000" },
        text: { primary: brand.seaMist, secondary: "#93A9AF" },
      },
    },
  },
  shape: { borderRadius: 14 },
  typography: {
    fontFamily: fontBody,
    h1: { fontSize: "1.9rem", fontWeight: 600 },
    h2: { fontSize: "1.25rem", fontWeight: 600 },
    h3: { fontSize: "1rem", fontWeight: 600 },
  },
  components: {
    MuiPaper: {
      defaultProps: { elevation: 0 },
    },
    MuiChip: { styleOverrides: { root: { fontWeight: 600 } } },
    MuiButton: {
      defaultProps: { disableElevation: true },
      styleOverrides: { root: { textTransform: "none", fontWeight: 600 } },
    },
  },
});

export const stateColor: Record<
  ClaimState,
  { bg: string; fg: string; label: string }
> = {
  decided: { bg: brand.seaGreen, fg: brand.midnight, label: "Decided" },
  in_progress: { bg: brand.marigold, fg: brand.midnight, label: "In progress" },
  awaiting_signoff: {
    bg: brand.coral,
    fg: brand.midnight,
    label: "Waiting for sign-off",
  },
  waiting: { bg: brand.cerulean, fg: "#FFFFFF", label: "Waiting" },
  needs_handler: {
    bg: brand.raspberry,
    fg: "#FFFFFF",
    label: "Left for a handler",
  },
};

export const todoColor: Record<
  TodoStatus,
  { bg: string; fg: string; label: string }
> = {
  todo: { bg: brand.cerulean, fg: "#FFFFFF", label: "To do" },
  in_progress: { bg: brand.marigold, fg: brand.midnight, label: "In progress" },
  done: { bg: brand.seaGreen, fg: brand.midnight, label: "Done" },
  left_for_handler: {
    bg: brand.raspberry,
    fg: "#FFFFFF",
    label: "Left for a handler",
  },
};

export const decisionColor: Record<
  Decision,
  { bg: string; fg: string; label: string }
> = {
  approve: { bg: brand.seaGreen, fg: brand.midnight, label: "Approved" },
  refer: { bg: brand.marigold, fg: brand.midnight, label: "Referred" },
  decline: { bg: brand.coral, fg: brand.midnight, label: "Declined" },
};
