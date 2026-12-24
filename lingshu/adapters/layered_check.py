"""按同一发布点增量核验原件。未取得连续记录则退回逐字全核。"""

from concurrent.futures import ThreadPoolExecutor
from time import monotonic

from . import ntfs_version, originals

SWEEP = 32
MAX_AGE = 300


def _continuous(start, end):
    """功能名：核对日志覆盖。
    适用条件：前后两次对同一工作台目录取样。
    子功能：要求同一卷和日志代次，期间无截断或倒退。
    不适用条件：不从事务时间或文件修改日期推断连续性。
    """
    return start and end and start[:2] == end[:2] and end[2] <= start[3] <= end[3]


def _group(entries, previous, mandatory, turn, serial, indexes):
    """功能名：验证一组原件。
    适用条件：受控位置表与当前索引快照一致。
    子功能：每件查打开资格与版本，强制重读本事项、变动件及轮到的冷件。
    不适用条件：跳过依赖、按最后修改时间放行或沿用失败结果。
    """
    probe = ntfs_version.Probe(serial)
    stamps = []
    for i in indexes:
        leaf, key, size, expected = entries[i]
        old = (
            previous[i]
            if previous and i not in mandatory and i % SWEEP != turn
            else None
        )
        stamp, raw = probe.inspect(leaf, size, old)
        if raw is not None:
            originals.verify_content(raw, key, size, expected)
        stamps.append(stamp)
    return stamps


class Coverage:
    """仅随当前索引快照存活，调用者持有文件库独占锁。"""

    def __init__(self):
        """功能名：初始化无覆盖状态。
        适用条件：创建或替换快照，或上次核验失败。
        子功能：清空上轮核验点、文件标识和轮读进度。
        不适用条件：不向磁盘保存版本或授权。
        """
        self.entries = ()
        self.folders = ()
        self.root = self.sources = None
        self.stamps = ()
        self.boundary = None
        self.turn = 0
        self.since = 0

    def recheck(self, root, sources, mandatory):
        """功能名：核对当前发布点的所有原件。
        适用条件：持锁，已验范围、清单和元数据，当前快照独享本对象。
        子功能：首次和到期时全核，其他轮次逐件核对变更，日志不可靠时回退全量核验。
        不适用条件：不能发现不经过文件系统且未被本轮重读的介质损坏。
        """
        previous, boundary, turn, since = (
            self.stamps,
            self.boundary,
            self.turn,
            self.since,
        )
        entries, folders = self.entries, self.folders
        if root != self.root or self.sources is not sources:
            entries = previous = ()
        self.__init__()
        try:
            start = ntfs_version.journal(root)
            if not start:
                return originals.recheck(root, sources)
            now = monotonic()
            if not _continuous(boundary, start) or not 0 <= now - since < MAX_AGE:
                previous, turn, since = (), 0, now
            tree = originals.ReadTree(root)
            if not entries:
                entries = [
                    (tree.locate(bucket, key), key, size, expected)
                    for bucket, key, size, expected in sources
                ]
                folders = tuple({(b, k[:2]): (b, k) for b, k, _, _ in sources}.values())
            else:
                for bucket, key in folders:
                    tree.locate(bucket, key)
            count = len(entries)
            workers = 2 if count >= 128 else 1
            if workers == 1:
                stamps = _group(
                    entries, previous, mandatory, turn, start[0], range(count)
                )
            else:
                stamps = [None] * count
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    results = [
                        pool.submit(
                            _group,
                            entries,
                            previous,
                            mandatory,
                            turn,
                            start[0],
                            range(i, count, workers),
                        )
                        for i in range(workers)
                    ]
                    for i, task in enumerate(results):
                        stamps[i::workers] = task.result()
            tree.reused.update(tree.directories)
            tree.finish()
            end = ntfs_version.journal(root)
            if not _continuous(start, end):
                raise OSError("journal_gap")
            self.entries, self.folders, self.root, self.sources = (
                entries,
                folders,
                root,
                sources,
            )
            self.stamps, self.boundary, self.turn, self.since = (
                stamps,
                start,
                (turn + 1) % SWEEP,
                since,
            )
        except OSError:
            originals.recheck(root, sources)
