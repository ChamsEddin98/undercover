import Typography from "@mui/material/Typography";
import { useLoaderData } from "react-router";
import { Panel } from "../components";

export function InstructionsPage() {
  const text = useLoaderData<string>();
  return (
    <>
      <Typography variant="h1" sx={{ mb: 1 }}>
        The agent's instructions
      </Typography>
      <Typography color="text.secondary" sx={{ mb: 3 }}>
        Read only. The agent fetches these from the backend for every claim.
      </Typography>
      <Panel>
        <Typography
          component="pre"
          aria-label="Instructions"
          sx={{ whiteSpace: "pre-wrap", fontFamily: "inherit", m: 0 }}
        >
          {text}
        </Typography>
      </Panel>
    </>
  );
}
