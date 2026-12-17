"""Local multi-person dance reframing."""
import argparse
from dataclasses import dataclass
from typing import Callable
import subprocess
import sys
import time
from pathlib import Path



def make_views(people, info, rate, choices):
    from camera import plan
    from export import LABEL
    views = []
    for choice in choices:
        i, mode = choice["id"], choice["mode"]
        if not (1 <= i <= len(people) and mode in LABEL):
            raise ValueError("请选择有效的人物和构图")
        zoom, dx, dy = (float(choice.get(k, d)) for k, d in (("zoom", 1), ("dx", 0), ("dy", 0)))
        if not (.6 <= zoom <= 1.6 and abs(dx) <= .5 and abs(dy) <= .5):
            raise ValueError("调整参数超出范围")
        crop = plan(people[i - 1], rate, info["width"], info["height"], mode, zoom, dx, dy)
        views.append(dict(id=i, mode=mode, zoom=zoom, dx=dx, dy=dy, **crop))
    if not views or len({(v["id"], v["mode"]) for v in views}) != len(views):
        raise ValueError("未选择人物或存在重复选择")
    return views


@dataclass
class Project:
    source: Path
    info: dict
    rate: float
    anchor: int
    views: list
    prepare: Callable
    save: Callable


def build_project(source, args, mode, progress=None):
    from analysis import analyze, probe
    from camera import associate, observations
    from export import export, LABEL
    if progress:
        progress("正在读取视频")
    info = probe(source)
    print(f"{source.name} · {info['width']}×{info['height']} · {info['duration']:.2f} 秒")
    data = analyze(source, info, min(args.rate, info["fps"]) if args.rate else None, args.refresh, progress)
    rate = data["rate"]
    if progress:
        progress("正在计算取景范围")
    anchor, tracks = associate(data["samples"], rate, args.people)
    print(f"识别 {len(tracks)} 人，编号参考时刻 {anchor/rate:.2f} 秒")
    people = [observations(track) for track in tracks]
    gaps = []
    for i, track in enumerate(tracks, 1):
        lost = [j for j, p in enumerate(track) if p is None]
        print(f"{i:02d} 识别 {len(track)-len(lost)}/{len(track)} 个采样点")
        gaps.append(lost)
    modes = list(LABEL) if mode in ("both", "edit") else [mode]
    ids = args.only or range(1, len(tracks) + 1)
    choices = [dict(id=i, mode=m) for m in modes for i in ids]
    manifest = dict(version=1, sha256=data["sha256"], info=info, rate=rate,
                    anchor=anchor, missing=gaps)
    def prepare(settings):
        return make_views(people, info, rate, settings)
    def save(views, report=None):
        return export(source, args.output.expanduser().resolve(), info, rate, views, manifest,
                      args.encoder, args.batch, report)
    views = prepare(choices)
    return Project(source, info, rate, anchor, views, prepare, save)


def main():
    parser = argparse.ArgumentParser(description="将固定机位群舞视频按人导出，开场从左至右编号。")
    parser.add_argument("video", type=Path, nargs="?")
    parser.add_argument("-o", "--output", type=Path, default=Path.home() / "Desktop",
                        help="父目录，每次新建独立文件夹")
    parser.add_argument("--mode", choices=["full", "close", "both"], default="both")
    parser.add_argument("--rate", type=float, help="每秒分析帧数，默认 8，有更密的已有结果时复用")
    parser.add_argument("--people", type=int, help="指定舞者总数，默认自动估计")
    parser.add_argument("--only", type=int, nargs="+", help="仅输出指定编号")
    parser.add_argument("--batch", type=int, choices=range(1, 11), default=5)
    parser.add_argument("--encoder", choices=["x264", "vt"], default="x264")
    parser.add_argument("--refresh", action="store_true", help="忽略已缓存的人体检测")
    parser.add_argument("--edit", action="store_true", help="打开本机页面，可在页面选择或拖入视频")
    args = parser.parse_args()
    start = time.monotonic()
    if not args.video and not args.edit:
        parser.error("请提供本地视频，或用 --edit 打开选片页面")
    if (args.rate is not None and not 1 <= args.rate <= 60) or (args.people is not None and args.people < 1):
        parser.error("需要 1–60 的分析帧率和正数人数")
    project = None
    if args.video:
        source = args.video.expanduser().resolve(strict=True)
        if not source.is_file():
            parser.error("需要一个视频文件")
        project = build_project(source, args, args.mode)
    if args.edit:
        from editor import edit
        edit(project, lambda movie, mode, report: build_project(movie, args, mode, report))
    else:
        print(f"分析完成 {time.monotonic()-start:.1f} 秒", flush=True)
        project.save(project.views)
        print(f"总耗时 {time.monotonic()-start:.1f} 秒")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("用户中止")
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        sys.exit(f"处理失败：{exc}")
