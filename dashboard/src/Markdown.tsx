import Box from "@mui/material/Box";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { fontMono } from "./theme";

const prose = {
  lineHeight: 1.65,
  // Blocks are spaced from the one before them, so the first and last need no
  // :first-child rules, which MUI's style engine warns about.
  "& > *": { my: 0 },
  "& > * + *": { mt: 1 },
  "& > * + h2": { mt: 3 },
  "& > * + h3": { mt: 2 },
  "& > h1 + *": { mt: 2 },
  "& h1": { fontSize: "1.5rem", fontWeight: 600 },
  "& h2": {
    fontSize: "1.15rem",
    fontWeight: 600,
    pb: 0.5,
    borderBottom: 1,
    borderColor: "divider",
  },
  "& > h2 + *, & > h3 + *": { mt: 1 },
  "& h3": { fontSize: "1rem", fontWeight: 600 },
  "& li > p": { my: 0 },
  "& ul, & ol": { pl: 3 },
  "& li": { my: 0.5 },
  "& li::marker": { color: "primary.main", fontWeight: 600 },
  "& strong": { fontWeight: 600 },
  "& code": {
    fontFamily: fontMono,
    fontSize: "0.85em",
    px: 0.75,
    py: 0.25,
    borderRadius: 1,
    bgcolor: "action.hover",
    color: "info.main",
  },
  "& pre": {
    p: 1.5,
    borderRadius: 1,
    bgcolor: "action.hover",
    overflowX: "auto",
  },
  "& pre code": { p: 0, bgcolor: "transparent", color: "inherit" },
  "& blockquote": {
    m: 0,
    my: 1,
    pl: 2,
    borderLeft: 3,
    borderColor: "secondary.main",
    color: "text.secondary",
  },
  "& table": { borderCollapse: "collapse", my: 1 },
  "& th, & td": {
    border: 1,
    borderColor: "divider",
    px: 1.5,
    py: 0.75,
    textAlign: "left",
  },
  "& a": { color: "info.main" },
};

const denseText = { fontSize: "0.875rem", lineHeight: 1.55 };

/** Markdown as formatted text. Raw HTML in the source is never rendered. */
export function Markdown({
  text,
  label,
  dense = false,
}: Readonly<{ text: string; label?: string; dense?: boolean }>) {
  return (
    <Box aria-label={label} sx={dense ? { ...prose, ...denseText } : prose}>
      <ReactMarkdown remarkPlugins={[remarkGfm]}>{text}</ReactMarkdown>
    </Box>
  );
}
