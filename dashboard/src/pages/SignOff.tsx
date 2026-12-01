import Alert from "@mui/material/Alert";
import Button from "@mui/material/Button";
import FormControl from "@mui/material/FormControl";
import InputLabel from "@mui/material/InputLabel";
import MenuItem from "@mui/material/MenuItem";
import Select from "@mui/material/Select";
import Stack from "@mui/material/Stack";
import Typography from "@mui/material/Typography";
import { useState } from "react";
import { useFetcher } from "react-router";
import type { Handler } from "../api";
import { money } from "../format";

export function SignOff({
  payout,
  handlers,
}: Readonly<{ payout: number; handlers: Handler[] }>) {
  const fetcher = useFetcher<{ error: string } | undefined>();
  const allowed = handlers.filter((handler) => handler.can_approve_over_limit);
  const [handlerId, setHandlerId] = useState(allowed[0]?.handler_id ?? "");
  return (
    <fetcher.Form method="post">
      <Typography sx={{ mt: 2, mb: 2 }}>
        A payout of {money(payout)} needs a handler's sign-off before it is
        paid.
      </Typography>
      <Stack direction="row" sx={{ gap: 2, alignItems: "center" }}>
        <FormControl size="small" sx={{ minWidth: 220 }}>
          <InputLabel id="handler-label">Handler</InputLabel>
          <Select
            labelId="handler-label"
            label="Handler"
            name="handler_id"
            value={handlerId}
            onChange={(event) => {
              setHandlerId(event.target.value);
            }}
          >
            {allowed.map((handler) => (
              <MenuItem key={handler.handler_id} value={handler.handler_id}>
                {handler.name}
              </MenuItem>
            ))}
          </Select>
        </FormControl>
        <Button
          type="submit"
          variant="contained"
          disabled={fetcher.state !== "idle" || !handlerId}
        >
          Sign off and pay
        </Button>
      </Stack>
      {fetcher.data?.error && (
        <Alert severity="error" sx={{ mt: 2 }}>
          {fetcher.data.error}
        </Alert>
      )}
    </fetcher.Form>
  );
}
