"""EWMA z-score detector. Baseline freezes while anomalous so an incident doesn't become the new normal."""

class Ewma:
    def __init__(self, floor, min_abs, alpha=0.1, z=4.0, need=3, warmup=12, rebase=360):
        self.floor, self.min_abs, self.alpha, self.z, self.need, self.warmup, self.rebase = floor, min_abs, alpha, z, need, warmup, rebase
        self.mean = self.var = 0.0
        self.n = self.streak = self.hot_run = 0

    def update(self, x):
        """Returns z-score if x is anomalous (sustained `need` samples), else None."""
        if self.n == 0:
            self.mean = x
        std = max(self.var ** 0.5, self.floor)  # floor stops tiny variance making noise look huge
        z = (x - self.mean) / std
        hot = self.n >= self.warmup and z > self.z and x > self.min_abs
        self.streak = self.streak + 1 if hot else 0
        self.hot_run = self.hot_run + 1 if hot else 0
        if self.hot_run >= self.rebase:  # abnormal for `rebase` samples (30 min at 5 s) is the new normal, e.g. a release that is slower for good
            self.mean, self.var, self.hot_run, self.streak = x, 0.0, 0, 0
            return None
        if not hot:  # freeze baseline during anomaly
            d = x - self.mean
            self.mean += self.alpha * d
            self.var = (1 - self.alpha) * (self.var + self.alpha * d * d)
        self.n += 1
        return z if self.streak >= self.need else None


if __name__ == "__main__":
    d = Ewma(floor=0.02, min_abs=0.1)
    noise = [0.02, 0.025, 0.018, 0.03, 0.022] * 6
    assert all(d.update(x) is None for x in noise), "false alarm on normal noise"
    assert d.update(0.5) is None and d.update(0.5) is None, "must need 3 sustained samples"
    assert d.update(0.5) is not None, "missed real spike"
    assert d.update(0.5) is not None, "baseline must stay frozen during incident"
    long = Ewma(floor=0.02, min_abs=0.1, rebase=50)
    for x in noise:
        long.update(x)
    alarms = [long.update(0.5) is not None for _ in range(120)]
    assert alarms[10] and not alarms[-1], "a permanent change must stop alerting after `rebase` samples"
    assert long.update(2.0) is None and long.update(2.0) is None and long.update(2.0) is not None, "a new spike after rebase must still alert"
    print("detect ok")
