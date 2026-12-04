"""Read selected S-57 feature classes from NOAA ENC cells (GDAL S57 driver via pyogrio)."""

from __future__ import annotations

import glob
import os
from pathlib import Path

import pandas as pd
import shapely
from pyogrio.raw import read

# S-57 CATSLC (category of shoreline construction) codes used here (IHO S-57 Appendix A).
CATSLC = {1: "breakwater", 2: "groyne", 3: "mole", 4: "pier (jetty)", 5: "promenade pier", 6: "wharf (quay)",
          7: "training wall", 8: "rip rap", 9: "revetment", 10: "sea wall", 11: "landing steps", 12: "ramp",
          13: "slipway", 14: "fender", 15: "solid face wharf", 16: "open face wharf", 17: "log ramp"}


def cells(root: str | Path) -> list[str]:
    return sorted(glob.glob(str(Path(root) / "*" / "ENC_ROOT" / "*" / "*.000")))


def read_layer(cell: str, layer: str) -> pd.DataFrame:
    """One S-57 object class from one cell (updates .001.. applied by GDAL). Empty if absent."""
    os.environ.setdefault("OGR_S57_OPTIONS", "UPDATES=APPLY,SPLIT_MULTIPOINT=ON,RETURN_PRIMITIVES=OFF,LNAM_REFS=ON")
    try:
        meta, _, geom, fields = read(cell, layer=layer)
    except Exception as exc:                      # layer not present in this cell
        if "not found" in str(exc).lower() or "layer" in str(exc).lower():
            return pd.DataFrame()
        raise
    df = pd.DataFrame({name: values for name, values in zip(meta["fields"], fields, strict=True)})
    df["geometry"] = shapely.from_wkb(geom)
    df["cell"] = Path(cell).stem
    df["layer"] = layer
    return df
