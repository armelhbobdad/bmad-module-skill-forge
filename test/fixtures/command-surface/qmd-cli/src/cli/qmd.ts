// An excerpt of qmd 2.9.0's src/cli/qmd.ts (MIT, Copyright (c) 2024-2026 Tobi Lutke): the dispatch switch that
// declares its commands, with each case body cut to one call. Lines differ from the original's.
import { parseCLI } from "./args";

async function runSkillsCommand(subcommand: string | undefined): Promise<void> {
  // a switch on a subcommand outside a command's case declares no command
  switch (subcommand) {
    case "list": return listSkills();
    case "get": return getSkill();
    case "path": return printSkillPath();
  }
}

async function main(): Promise<void> {
  const cli = parseCLI(process.argv.slice(2));
  const subcommand = cli.args[0];
  switch (cli.command) {
    case "context": {
      switch (subcommand) {
        case "add": {
          await addContext(cli.args.slice(1));
          break;
        }
        case "list": {
          listContexts();
          break;
        }
        case "rm":
        case "remove": {
          removeContext(cli.args[1]);
          break;
        }
        default:
          console.error("Usage: qmd context <add|list|rm>");
          process.exit(1);
      }
      break;
    }
    case "get": {
      await getDocument(cli.args[0]);
      break;
    }
    case "multi-get": {
      await multiGet(cli.args[0]);
      break;
    }
    case "ls": {
      listFiles(cli.args[0]);
      break;
    }
    case "collection": {
      switch (subcommand) {
        case "list": {
          collectionList();
          break;
        }
        case "add": {
          await collectionAdd(cli.args[1], cli.values.name);
          break;
        }
        case "remove":
        case "rm": {
          collectionRemove(cli.args[1]);
          break;
        }
        case "rename":
        case "mv": {
          collectionRename(cli.args[1], cli.args[2]);
          break;
        }
        case "set-update":
        case "update-cmd": {
          collectionSetUpdate(cli.args[1], cli.args[2]);
          break;
        }
        case "include":
        case "exclude": {
          collectionToggle(subcommand === "include", cli.args[1]);
          break;
        }
        case "show":
        case "info": {
          collectionShow(cli.args[1]);
          break;
        }
        case "metadata": {
          collectionMetadata(cli.args[1]);
          break;
        }
        case "help":
        case undefined: {
          console.log(`Usage: qmd collection <command> { list, add, remove }`);
          break;
        }
        default:
          console.error(`Unknown subcommand: ${subcommand}`);
          process.exit(1);
      }
      break;
    }
    case "init":
      initIndex();
      break;
    case "status":
      await showStatus();
      break;
    case "doctor":
      await runDoctor();
      break;
    case "update":
      await updateCollections();
      break;
    case "trust":
      await runTrust(cli.args);
      break;
    case "embed":
      await embed(cli.values);
      break;
    case "pull": {
      await pullModels();
      break;
    }
    case "search":
      await search(cli.query);
      break;
    case "vsearch":
    case "vector-search": // undocumented alias
      await vectorSearch(cli.query);
      break;
    case "query":
    case "deep-search": // undocumented alias
      await querySearch(cli.query);
      break;
    case "bench": {
      await runBench(cli.args[0]);
      break;
    }
    case "mcp": {
      const stopped = await stopDaemon();
      // a switch on anything else inside a case declares no command
      switch (stopped.outcome) {
        case "not-running":
          break;
        case "stopped":
          break;
      }
      break;
    }
    case "skills": {
      await runSkillsCommand(subcommand);
      break;
    }
    case "skill": {
      switch (subcommand) {
        case "show": {
          showSkill();
          break;
        }
        case "install": {
          await installSkill(cli.values);
          break;
        }
        case "help":
        case undefined: {
          console.log("Usage: qmd skill <show|install>");
          break;
        }
        default:
          process.exit(1);
      }
      break;
    }
    case "cleanup": {
      await cleanup(cli.values);
      break;
    }
    default:
      console.error(`Unknown command: ${cli.command}`);
      process.exit(1);
  }
}

main();
