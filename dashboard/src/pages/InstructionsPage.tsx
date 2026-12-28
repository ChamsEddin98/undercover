import Typography from "@mui/material/Typography";
import { useLoaderData } from "react-router";
import { Panel } from "../components";
import type { Instructions } from "../loaders";
import { Markdown } from "../Markdown";

export function InstructionsPage() {
  const { queue, claim } = useLoaderData<Instructions>();
  return (
    <>
      <Typography variant="h1" sx={{ mb: 1 }}>
        The agent's instructions
      </Typography>
      <Typography color="text.secondary" sx={{ mb: 3 }}>
        Read only. The agent fetches these from the backend for every run and
        every claim.
      </Typography>
      <Typography variant="h2" sx={{ mb: 1.5 }}>
        Running the queue
      </Typography>
      <Panel>
        <Markdown text={queue} label="Running the queue" />
      </Panel>
      <Typography variant="h2" sx={{ mt: 4, mb: 1.5 }}>
        Working a claim
      </Typography>
      <Panel>
        <Markdown text={claim} label="Working a claim" />
      </Panel>
    </>
  );
}
