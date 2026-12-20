use std::{env, process::ExitCode};

const USAGE: &str = "Usage: projivator [--help | --version]";
const HELP: &str = "Projivator
Development Workspace Manager

Navigate your development workspace.

Usage: projivator [--help | --version]

Select a project to open in a new Zed window.
Enter 0 to exit. Set NO_COLOR=1 to disable colors.
  --help     Show this help
  --version  Print the application version";

fn main() -> ExitCode {
    let mut args = env::args_os().skip(1);
    match (args.next(), args.next()) {
        (None, None) => println!("{}", projivator::prototype_message()),
        (Some(arg), None) if arg == "--help" => println!("{HELP}"),
        (Some(arg), None) if arg == "--version" => match projivator::version() {
            Some(version) => println!("{version}"),
            None => {
                eprintln!("Missing or invalid VERSION file.");
                return ExitCode::FAILURE;
            }
        },
        _ => {
            eprintln!("{USAGE}");
            return ExitCode::from(2);
        }
    }
    ExitCode::SUCCESS
}
