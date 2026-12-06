import { register } from "node:module";

register(new URL("./register-test-alias-hook.mjs", import.meta.url).href, {
  parentURL: import.meta.url,
});