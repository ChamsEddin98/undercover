import Box from "@mui/material/Box";
import Chip from "@mui/material/Chip";
import LinearProgress from "@mui/material/LinearProgress";
import Stack from "@mui/material/Stack";
import Typography from "@mui/material/Typography";
import { AnimatePresence, motion } from "motion/react";
import { Link } from "react-router";
import type { Run } from "../api";
import { Panel } from "../components";
import { time } from "../format";
import { fontMono, todoColor } from "../theme";

const RUN_LABEL: Record<Run["state"], string> = {
  running: "Running",
  finished: "Finished",
  stopped: "Stopped",
};

function finished(run: Run): number {
  return run.todos.filter(
    (todo) => todo.status === "done" || todo.status === "left_for_handler",
  ).length;
}

/** The latest run of the queue: its to-do list as it fills in and is ticked off,
 * and the summary when it ends. The summary is model text, so it is shown as
 * plain text, never as Markdown. */
export function RunPanel({ run }: Readonly<{ run: Run }>) {
  const done = finished(run);
  const total = run.todos.length;
  return (
    <Panel>
      <Stack
        direction="row"
        sx={{ alignItems: "center", gap: 1.5, mb: 2, flexWrap: "wrap" }}
      >
        <Typography variant="h2">
          {run.state === "running" ? "The agent's run" : "The last run"}
        </Typography>
        <Chip size="small" label={RUN_LABEL[run.state]} />
        <Typography variant="body2" color="text.secondary">
          At most {run.cap} claims, started {time(run.started_at)}
        </Typography>
      </Stack>
      {total === 0 ? (
        <Typography color="text.secondary">
          The agent is planning its work.
        </Typography>
      ) : (
        <>
          <Typography variant="body2" aria-label="Run progress" sx={{ mb: 1 }}>
            {done} of {total} done
          </Typography>
          <LinearProgress
            variant="determinate"
            value={(100 * done) / total}
            aria-label="Run progress bar"
            sx={{ mb: 2, borderRadius: 1 }}
          />
          <Box component="ol" aria-label="To-do list" sx={{ p: 0, m: 0 }}>
            <AnimatePresence initial={false}>
              {run.todos.map((todo) => {
                const { bg, fg, label } = todoColor[todo.status];
                return (
                  <motion.li
                    key={todo.claim_id}
                    layout
                    initial={{ opacity: 0, y: 6 }}
                    animate={{ opacity: 1, y: 0 }}
                    transition={{ duration: 0.2, ease: "easeOut" }}
                    style={{ listStyle: "none" }}
                  >
                    <Stack
                      direction="row"
                      sx={{ alignItems: "center", gap: 1.5, py: 0.75 }}
                    >
                      <Chip
                        size="small"
                        label={label}
                        sx={{ bgcolor: bg, color: fg, minWidth: 128 }}
                      />
                      <Box
                        component={Link}
                        to={`/claims/${todo.claim_id}`}
                        sx={{
                          fontFamily: fontMono,
                          color: "info.main",
                          fontWeight: 600,
                        }}
                      >
                        {todo.claim_id}
                      </Box>
                      <Typography variant="body2">{todo.text}</Typography>
                    </Stack>
                  </motion.li>
                );
              })}
            </AnimatePresence>
          </Box>
        </>
      )}
      {run.summary && (
        <Box sx={{ mt: 2 }}>
          <Typography variant="h3" sx={{ mb: 0.5 }}>
            Summary for the handlers
          </Typography>
          <Typography aria-label="Run summary" sx={{ whiteSpace: "pre-wrap" }}>
            {run.summary}
          </Typography>
        </Box>
      )}
    </Panel>
  );
}
