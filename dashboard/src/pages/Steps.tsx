import Box from "@mui/material/Box";
import ButtonBase from "@mui/material/ButtonBase";
import Collapse from "@mui/material/Collapse";
import { alpha } from "@mui/material/styles";
import LinearProgress from "@mui/material/LinearProgress";
import Typography from "@mui/material/Typography";
import { motion } from "motion/react";
import { useState } from "react";
import type { Step } from "../api";
import { Panel } from "../components";
import { label, time } from "../format";
import { type JsonContainer, parseJson } from "../json";
import { JsonView } from "../JsonView";
import { Markdown } from "../Markdown";
import { brand, fontMono } from "../theme";

type Look = "message" | "call" | "result" | "refused" | "error";

const LOOK: Record<Look, { color: string; tag: string }> = {
  message: { color: brand.marigold, tag: "Agent" },
  call: { color: brand.cerulean, tag: "Call" },
  result: { color: brand.seaGreen, tag: "Result" },
  refused: { color: brand.raspberry, tag: "Refused" },
  error: { color: brand.raspberry, tag: "Error" },
};

function lookOf(step: Step): Look {
  if (step.kind === "message") return "message";
  if (step.kind === "error") return "error";
  if (step.kind === "tool_call") return "call";
  return step.content.startsWith("Refused") ? "refused" : "result";
}

function title(step: Step): string {
  if (step.kind === "message") return "The agent says";
  if (step.kind === "error") return "The agent failed";
  const tool = label(step.name);
  return step.kind === "tool_call" ? `Calls ${tool}` : `Result from ${tool}`;
}

/** A one-line hint of what's inside, shown while the step is folded. */
function preview(step: Step, json: JsonContainer | undefined): string {
  if (json !== undefined) {
    const keys = Object.keys(json);
    if (Array.isArray(json)) return `${String(keys.length)} items`;
    const more = keys.length > 4 ? "…" : "";
    return `${String(keys.length)} fields: ${keys.slice(0, 4).join(", ")}${more}`;
  }
  const text = step.content.replace(/[#*`]/g, "").replace(/\s+/g, " ").trim();
  return text.length > 140 ? `${text.slice(0, 140)}…` : text;
}

function Body({
  step,
  json,
}: Readonly<{ step: Step; json: JsonContainer | undefined }>) {
  if (json !== undefined) return <JsonView value={json} />;
  if (step.kind === "message" || step.content.trimStart().startsWith("#"))
    return <Markdown text={step.content} dense />;
  return (
    <Typography
      variant="body2"
      sx={{ fontFamily: fontMono, fontSize: "0.75rem", whiteSpace: "pre-wrap" }}
    >
      {step.content}
    </Typography>
  );
}

function StepRow({ step }: Readonly<{ step: Step }>) {
  const look = lookOf(step);
  const { color, tag } = LOOK[look];
  const json = parseJson(step.content);
  const noArgs = step.kind === "tool_call" && step.content.trim() === "{}";
  const [open, setOpen] = useState(
    look === "message" || look === "refused" || look === "error",
  );
  const hint = noArgs ? "No arguments" : preview(step, json);

  return (
    <motion.li
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.25, ease: "easeOut" }}
      style={{ listStyle: "none", marginBottom: 8 }}
    >
      <Box
        sx={{
          borderRadius: 1.5,
          border: 1,
          borderColor: alpha(color, 0.45),
          bgcolor: alpha(color, 0.06),
          overflow: "hidden",
        }}
      >
        <ButtonBase
          onClick={() => {
            setOpen(!open);
          }}
          disabled={noArgs}
          aria-expanded={noArgs ? undefined : open}
          sx={{
            width: "100%",
            justifyContent: "flex-start",
            textAlign: "left",
            gap: 1,
            px: 1.5,
            py: 1,
            "&:hover": { bgcolor: "action.hover" },
            "&.Mui-disabled": { opacity: 1 },
          }}
        >
          <Box
            component="span"
            sx={{
              flexShrink: 0,
              fontSize: "0.65rem",
              fontWeight: 700,
              letterSpacing: "0.04em",
              textTransform: "uppercase",
              px: 0.75,
              py: 0.25,
              borderRadius: 1,
              bgcolor: color,
              color: color === brand.raspberry ? "#FFFFFF" : brand.midnight,
            }}
          >
            {tag}
          </Box>
          <Box sx={{ minWidth: 0, flex: 1 }}>
            <Typography variant="body2" sx={{ fontWeight: 600 }}>
              {title(step)}
            </Typography>
            {(!open || noArgs) && (
              <Typography
                variant="caption"
                color="text.secondary"
                noWrap
                component="div"
              >
                {hint}
              </Typography>
            )}
          </Box>
          <Typography
            variant="caption"
            color="text.secondary"
            sx={{ flexShrink: 0 }}
          >
            {time(step.created_at)}
          </Typography>
          {!noArgs && (
            <Box
              component="span"
              aria-hidden
              sx={{
                flexShrink: 0,
                color: "text.secondary",
                transition: "transform 150ms",
                transform: open ? "rotate(90deg)" : "none",
              }}
            >
              ▸
            </Box>
          )}
        </ButtonBase>
        {!noArgs && (
          <Collapse in={open} unmountOnExit>
            <Box
              sx={{
                px: 1.5,
                pb: 1.5,
                pt: 0.5,
                maxHeight: 420,
                overflow: "auto",
              }}
            >
              <Body step={step} json={json} />
            </Box>
          </Collapse>
        )}
      </Box>
    </motion.li>
  );
}

export function Steps({
  steps,
  working,
}: Readonly<{ steps: Step[]; working: boolean }>) {
  return (
    <Panel title="What the agent did">
      {working && (
        <LinearProgress
          aria-label="The agent is working"
          sx={{ mb: 2, borderRadius: 1 }}
        />
      )}
      {steps.length === 0 ? (
        <Typography color="text.secondary">No steps yet.</Typography>
      ) : (
        <Box component="ol" aria-label="Agent steps" sx={{ p: 0, m: 0 }}>
          {steps.map((step) => (
            <StepRow key={step.step_id} step={step} />
          ))}
        </Box>
      )}
    </Panel>
  );
}
