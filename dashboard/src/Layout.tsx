import Box from "@mui/material/Box";
import Stack from "@mui/material/Stack";
import Typography from "@mui/material/Typography";
import {
  NavLink,
  Outlet,
  isRouteErrorResponse,
  useRouteError,
} from "react-router";
import { fontAccent } from "./theme";

const navLink = {
  color: "text.secondary",
  textDecoration: "none",
  fontWeight: 600,
  px: 1.5,
  py: 0.75,
  borderRadius: 2,
  "&.active": { color: "text.primary", bgcolor: "background.paper" },
  "&:focus-visible": { outline: "2px solid", outlineColor: "info.main" },
};

function Header() {
  return (
    <Stack
      component="header"
      direction="row"
      sx={{ alignItems: "center", gap: 3, flexWrap: "wrap", mb: 4 }}
    >
      <Box>
        <Typography variant="h1" component="p">
          UnderCover
        </Typography>
        <Typography sx={{ fontFamily: fontAccent, fontSize: "1.1rem" }}>
          Claims, decided with care
        </Typography>
      </Box>
      <Stack component="nav" direction="row" sx={{ gap: 1, ml: "auto" }}>
        <Box component={NavLink} to="/" end sx={navLink}>
          Queue
        </Box>
        <Box component={NavLink} to="/instructions" sx={navLink}>
          Instructions
        </Box>
      </Stack>
    </Stack>
  );
}

export function Layout() {
  return (
    <Box sx={{ maxWidth: 1200, mx: "auto", px: { xs: 2, md: 4 }, py: 4 }}>
      <Header />
      <Box component="main">
        <Outlet />
      </Box>
    </Box>
  );
}

export function ErrorPage() {
  const error = useRouteError();
  let message = "Something went wrong";
  if (isRouteErrorResponse(error)) message = error.statusText;
  if (error instanceof Error) message = error.message;
  return (
    <Box sx={{ maxWidth: 1200, mx: "auto", px: 4, py: 4 }}>
      <Header />
      <Typography variant="h1">Page not available</Typography>
      <Typography sx={{ mt: 1 }}>{message}</Typography>
    </Box>
  );
}
