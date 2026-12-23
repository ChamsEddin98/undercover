import Box from "@mui/material/Box";
import ButtonBase from "@mui/material/ButtonBase";
import type { Theme } from "@mui/material/styles";
import { useState } from "react";
import type { Json, JsonScalar } from "./json";
import { brand, fontMono } from "./theme";

// Each token type keeps readable contrast in both colour schemes.
const tone = (light: string, dark: string) => (theme: Theme) => ({
  color: light,
  ...theme.applyStyles("dark", { color: dark }),
});
const keyTone = tone(brand.cerulean, "#4FB8DC");
const stringTone = tone("#04805F", "#6BEBC9");
const numberTone = tone("#8A5F00", "#FFDA8F");
const literalTone = tone("#C0294F", brand.coral);
const mutedTone = tone("#5C7F8A", "#93A9AF");

function Scalar({ value }: Readonly<{ value: JsonScalar }>) {
  if (typeof value === "string")
    return (
      <Box component="span" sx={stringTone}>
        "{value}"
      </Box>
    );
  if (typeof value === "number")
    return (
      <Box component="span" sx={numberTone}>
        {value}
      </Box>
    );
  return (
    <Box component="span" sx={literalTone}>
      {value === null ? "null" : String(value)}
    </Box>
  );
}

function Node({
  name,
  value,
  depth,
}: Readonly<{ name?: string; value: Json; depth: number }>) {
  const container = typeof value === "object" && value !== null;
  const entries = container ? Object.entries(value) : [];
  const [open, setOpen] = useState(depth < 1 || entries.length <= 3);
  const isArray = Array.isArray(value);
  const label = name !== undefined && (
    <>
      <Box component="span" sx={keyTone}>
        {name}
      </Box>
      <Box component="span" sx={mutedTone}>
        {": "}
      </Box>
    </>
  );

  if (!container)
    return (
      <Box sx={{ pl: 2.25 }}>
        {label}
        <Scalar value={value} />
      </Box>
    );

  const [opener, closer] = isArray ? ["[", "]"] : ["{", "}"];
  const noun = isArray ? "item" : "field";
  const plural = entries.length === 1 ? "" : "s";
  const count = `${String(entries.length)} ${noun}${plural}`;
  if (entries.length === 0)
    return (
      <Box sx={{ pl: 2.25 }}>
        {label}
        <Box component="span" sx={mutedTone}>
          {opener}
          {closer}
        </Box>
      </Box>
    );

  return (
    <Box>
      <ButtonBase
        onClick={() => {
          setOpen(!open);
        }}
        aria-expanded={open}
        sx={{
          font: "inherit",
          borderRadius: 0.5,
          px: 0.25,
          "&:hover": { bgcolor: "action.hover" },
        }}
      >
        <Box
          component="span"
          aria-hidden
          sx={[
            mutedTone,
            {
              display: "inline-block",
              width: 14,
              transition: "transform 150ms",
              transform: open ? "rotate(90deg)" : "none",
            },
          ]}
        >
          ▸
        </Box>
        {label}
        <Box component="span" sx={mutedTone}>
          {opener}
          {!open && ` ${count} ${closer}`}
        </Box>
      </ButtonBase>
      {open && (
        <Box
          sx={{
            ml: 0.75,
            pl: 1,
            borderLeft: 1,
            borderColor: "divider",
          }}
        >
          {entries.map(([key, child]) => (
            <Node
              key={key}
              name={isArray ? undefined : key}
              value={child}
              depth={depth + 1}
            />
          ))}
        </Box>
      )}
      {open && (
        <Box component="span" sx={[mutedTone, { pl: 2.25 }]}>
          {closer}
        </Box>
      )}
    </Box>
  );
}

/** A JSON value as a coloured tree whose objects and arrays fold. */
export function JsonView({ value }: Readonly<{ value: Json }>) {
  return (
    <Box
      sx={{
        fontFamily: fontMono,
        fontSize: "0.75rem",
        lineHeight: 1.7,
        wordBreak: "break-word",
      }}
    >
      <Node value={value} depth={0} />
    </Box>
  );
}
