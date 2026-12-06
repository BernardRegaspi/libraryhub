import { register } from "node:module";
import { pathToFileURL } from "node:url";

register(new URL("./register-test-alias-hook.mjs", import.meta.url).href, {
  parentURL: import.meta.url,
});