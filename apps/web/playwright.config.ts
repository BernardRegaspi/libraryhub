import { defineConfig } from "@playwright/test";

const testArgv = process.argv.slice(2);

function argvIncludesLoginSpec(argv: string[]): boolean {
  return argv.some((arg) => /login\.spec/.test(arg));
}

function argvIncludesStaffRolesSpec(argv: string[]): boolean {
  return argv.some((arg) => /staff-roles\.spec/.test(arg));
}

function argvIncludesLabelsSpec(argv: string[]): boolean {
  return argv.some((arg) => /labels\.spec/.test(arg));
}

function argvIncludesAttendanceDeskSpec(argv: string[]): boolean {
  return argv.some((arg) => /attendance-desk\.spec/.test(arg));
}

function argvIncludesVisitorStatisticsSpec(argv: string[]): boolean {
  return argv.some((arg) => /visitor-statistics\.spec/.test(arg));
}

function argvIncludesOtherSpecs(argv: string[]): boolean {
  return argv.some(
    (arg) =>
      /\.spec\.ts/.test(arg) &&
      !/login\.spec/.test(arg) &&
      !/staff-roles\.spec/.test(arg) &&
      !/labels\.spec/.test(arg) &&
      !/attendance-desk\.spec/.test(arg) &&
      !/visitor-statistics\.spec/.test(arg),
  );
}

function argvNamesAnySpec(argv: string[]): boolean {
  return argv.some((arg) => /\.spec\.ts/.test(arg));
}

const namesAnySpec = argvNamesAnySpec(testArgv);
const loginSpecsRequested =
  !namesAnySpec || argvIncludesLoginSpec(testArgv);
const staffRolesSpecsRequested =
  !namesAnySpec || argvIncludesStaffRolesSpec(testArgv);
const labelsSpecsRequested =
  !namesAnySpec || argvIncludesLabelsSpec(testArgv);
const attendanceDeskSpecsRequested =
  !namesAnySpec || argvIncludesAttendanceDeskSpec(testArgv);
const visitorStatisticsSpecsRequested =
  !namesAnySpec || argvIncludesVisitorStatisticsSpec(testArgv);
const otherSpecsRequested =
  !namesAnySpec || argvIncludesOtherSpecs(testArgv);

const defaultWebServer = {
  command: "npm run dev",
  url: "http://127.0.0.1:3000",
  reuseExistingServer: true,
};

const loginWebServer = {
  command: "npm run dev -- -p 3001",
  url: "http://127.0.0.1:3001",
  reuseExistingServer: true,
  env: {
    API_PROXY_TARGET: "http://127.0.0.1:8799",
  },
};

const staffRolesWebServer = {
  command: "npm run dev -- -p 3002",
  url: "http://127.0.0.1:3002",
  reuseExistingServer: true,
  env: {
    API_PROXY_TARGET: "http://127.0.0.1:8800",
  },
};

const labelsWebServer = {
  command: "npm run dev -- -p 3003",
  url: "http://127.0.0.1:3003",
  reuseExistingServer: true,
  env: {
    API_PROXY_TARGET: "http://127.0.0.1:8801",
  },
};

const attendanceDeskWebServer = {
  command: "npm run dev -- -p 3004",
  url: "http://127.0.0.1:3004",
  reuseExistingServer: true,
  env: {
    API_PROXY_TARGET: "http://127.0.0.1:8802",
  },
};

const visitorStatisticsWebServer = {
  command: "npm run build && npx next start -p 3005",
  url: "http://127.0.0.1:3005",
  reuseExistingServer: true,
  timeout: 600_000,
  env: {
    API_PROXY_TARGET: "http://127.0.0.1:8803",
  },
};

const webServers = [];
if (otherSpecsRequested) {
  webServers.push(defaultWebServer);
}
if (loginSpecsRequested) {
  webServers.push(loginWebServer);
}
if (staffRolesSpecsRequested) {
  webServers.push(staffRolesWebServer);
}
if (labelsSpecsRequested) {
  webServers.push(labelsWebServer);
}
if (attendanceDeskSpecsRequested) {
  webServers.push(attendanceDeskWebServer);
}
if (visitorStatisticsSpecsRequested) {
  webServers.push(visitorStatisticsWebServer);
}

export default defineConfig({
  testDir: "tests",
  webServer:
    webServers.length === 1 ? webServers[0] : webServers,
  projects: [
    {
      name: "default",
      testIgnore: [
        /login\.spec\.ts/,
        /staff-roles\.spec\.ts/,
        /labels\.spec\.ts/,
        /attendance-desk\.spec\.ts/,
        /visitor-statistics\.spec\.ts/,
      ],
      use: {
        baseURL: "http://127.0.0.1:3000",
      },
    },
    {
      name: "login",
      testMatch: /login\.spec\.ts/,
      use: {
        baseURL: "http://127.0.0.1:3001",
      },
    },
    {
      name: "staff-roles",
      testMatch: /staff-roles\.spec\.ts/,
      use: {
        baseURL: "http://127.0.0.1:3002",
      },
    },
    {
      name: "labels",
      testMatch: /labels\.spec\.ts/,
      use: {
        baseURL: "http://127.0.0.1:3003",
      },
    },
    {
      name: "attendance-desk",
      testMatch: /attendance-desk\.spec\.ts/,
      use: {
        baseURL: "http://127.0.0.1:3004",
      },
    },
    {
      name: "visitor-statistics",
      testMatch: /visitor-statistics\.spec\.ts/,
      use: {
        baseURL: "http://127.0.0.1:3005",
      },
    },
  ],
});