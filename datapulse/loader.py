"""Reading inputs."""
import pandas as pd


def load_csv(file) -> pd.DataFrame:
    """Read a CSV from a path or file-like object (Streamlit upload).
    TODO: handle empty file, encoding errors, and very wide files with a clear error."""
    raise NotImplementedError


def load_code(file) -> str:
    """Return source text from a .py file, or concatenated code cells of a .ipynb.
    TODO: for notebooks keep a cell/line mapping so findings can point to a location."""
    raise NotImplementedError
