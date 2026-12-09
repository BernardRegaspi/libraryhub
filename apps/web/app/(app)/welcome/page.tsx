export const instant = false;

const WELCOME_MESSAGE =
  "You are signed in. A librarian still needs to assign your access.";

export default function WelcomePage() {
  return (
    <div className="flex min-h-[50vh] items-center justify-center px-6">
      <p className="max-w-lg text-center text-sm text-foreground">{WELCOME_MESSAGE}</p>
    </div>
  );
}