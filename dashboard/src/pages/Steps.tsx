import Box from "@mui/material/Box";
import LinearProgress from "@mui/material/LinearProgress";
import Typography from "@mui/material/Typography";
import { motion } from "motion/react";
import type { Step } from "../api";
import { Panel } from "../components";
import { label, time } from "../format";
import { fontMono } from "../theme";

const KIND = {
  tool_call: "Calls",
  tool_result: "Result from",
  message: "Says",
} as const;

function StepRow({ step }: Readonly<{ step: Step }>) {
  return (
    <motion.li
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.25, ease: "easeOut" }}
      style={{ listStyle: "none", marginBottom: 12 }}
    >
      <Typography variant="body2" color="text.secondary">
        {time(step.created_at)} · {KIND[step.kind]}{" "}
        {step.kind === "message" ? "the agent" : label(step.name)}
      </Typography>
      <Typography
        variant="body2"
        sx={{
          fontFamily: step.kind === "message" ? undefined : fontMono,
          fontSize: step.kind === "message" ? undefined : "0.75rem",
          whiteSpace: "pre-wrap",
          wordBreak: "break-word",
          maxHeight: 120,
          overflow: "auto",
        }}
      >
        {step.content}
      </Typography>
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
