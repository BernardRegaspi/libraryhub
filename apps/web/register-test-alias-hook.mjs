import { pathToFileURL } from "node:url";

export async function resolve(specifier, context, nextResolve) {
  if (specifier.startsWith("@/")) {
    const bare = specifier.slice(2);
    const file = new URL(`./${bare}.ts`, pathToFileURL(`${process.cwd()}/`));
    return nextResolve(file.href, context);
  }
  return nextResolve(specifier, context);
}