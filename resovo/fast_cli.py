"""Light console entry for help and version probes."""
import sys

_HELP = "usage: resovo [-h] [--home HOME] [--version]\n              {init,import,status,inbox,rebuild,record,signoff,approve,checkpoint,receipt,sync,diff,gate,export,episode,discover,provenance,progress,align,references,portfolio,economics,skill,memory,bench}\n              ...\n\nResovo: AI-native personal research lab kernel (CLI).\n\npositional arguments:\n  {init,import,status,inbox,rebuild,record,signoff,approve,checkpoint,receipt,sync,diff,gate,export,episode,discover,provenance,progress,align,references,portfolio,economics,skill,memory,bench}\n    init                Initialize RESOVO_HOME or a new project.\n    import              Import an existing research directory in-place.\n    status              Show workspace or project research status.\n    inbox               Show high-value human scientific decision inbox.\n    rebuild             Rebuild SQLite index from JSONL/YAML ground truth.\n    record              Record a typed research primitive.\n    signoff             Independent human signoff bound to current manuscript\n                        SHA-256 & claim versions.\n    approve             Approve a PENDING_HUMAN_APPROVAL proposal as a\n                        version-bound HUMAN_SIGNED judgment.\n    checkpoint          Create or list immutable Scientific Checkpoints.\n    receipt             Execute a command and record L2 execution receipt.\n    sync                Passively detect disk edits/deletions, propagate\n                        invalidation, and surface new assets.\n    diff                Compare two files with checkpoint-backed scientific\n                        delta.\n    gate                Evaluate L1\u2013L4 graded release gate over active paper\n                        closure.\n    export              Export Integrity Bundle or Scientific Fact Pack.\n    episode             Manage goal-driven Research Episodes.\n    discover            Register research opportunity, novelty dossier, or\n                        Go/No-Go decision.\n    provenance          Record or inspect 3-axis Human Contribution Provenance\n                        Ledger.\n    progress            Compute checkpoint-based 5-axis non-compensatory\n                        Scientific Progress Report.\n    align               Check Research Alignment against frozen Constitution.\n    references          Extract or verify primary-source references.\n    portfolio           Portfolio overview and cross-paper overlap check.\n    economics           Research Economics cost & value ledger report.\n    skill               Locate, verify, or install bundled Host-Agent research\n                        skills.\n    memory              Personal research memory, failure-route reuse, and\n                        cross-session handoff.\n    bench               Run built-in L1 contract suites or analyze a real\n                        paired Six-Arm study.\n\noptional arguments:\n  -h, --help            show this help message and exit\n  --home HOME           Override RESOVO_HOME directory.\n  --version             show program's version number and exit\n"
def _resolve_version() -> str:
    try:
        from importlib.metadata import version as _pv
        return _pv("resovo")
    except Exception:
        from resovo import __version__ as _v
        return _v

_VERSION = "resovo " + _resolve_version() + "\n"


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (["--help"], ["-h"]):
        print(_HELP, end="")
        return 0
    if args == ["--version"]:
        print(_VERSION, end="")
        return 0
    from resovo import cli as full_cli
    return full_cli.main(args)


if __name__ == "__main__":
    raise SystemExit(main())
