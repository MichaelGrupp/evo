"""
Public NumPy type aliases used by evo's APIs.

Array aliases constrain dtypes.
Semantic aliases add descriptive shape metadata that type checkers don't enforce.
The …Like aliases accept NumPy or castable types.
"""

from typing import Annotated, Any

import numpy as np
from numpy.typing import ArrayLike, NDArray

# Do not constrain precision: callers may use float32, float64, etc.
FloatArray = NDArray[np.floating[Any]]
FloatScalar = float | np.floating[Any]
IntArray = NDArray[np.integer[Any]]
# Positions, timestamps, and matrices can also arrive as integer arrays.
RealArray = NDArray[np.floating[Any] | np.integer[Any]]

Array1D = Annotated[RealArray, "shape: (N,)"]
FloatArray1D = Annotated[FloatArray, "shape: (N,)"]
TimestampArray = Annotated[Array1D, "timestamp values"]
IndexArray = Annotated[IntArray, "shape: (N,)"]

Vector3 = Annotated[RealArray, "shape: (3,)"]
Vector3Array = Annotated[RealArray, "shape: (N, 3)"]
Mat3x3 = Annotated[RealArray, "shape: (3, 3)"]
Mat4x4 = Annotated[RealArray, "shape: (4, 4)"]
SO3 = Annotated[Mat3x3, "rotation matrix"]
SE3 = Annotated[Mat4x4, "rigid-body transformation"]
Sim3 = Annotated[Mat4x4, "similarity transformation"]
PositionsXYZ = Annotated[Vector3Array, "columns: x, y, z"]
EulerAngles = Annotated[FloatArray, "shape: (N, 3); Euler angles in radians"]
QuaternionsWXYZ = Annotated[RealArray, "shape: (N, 4); columns: w, x, y, z"]

# Input forms that are converted to arrays by their consumers.
PositionsXYZLike = Annotated[ArrayLike, "shape: (N, 3); columns: x, y, z"]
QuaternionsWXYZLike = Annotated[
    ArrayLike, "shape: (N, 4); columns: w, x, y, z"
]
TimestampArrayLike = Annotated[ArrayLike, "shape: (N,); timestamp values"]
Vector3Like = Annotated[ArrayLike, "shape: (3,)"]
SO3Like = Annotated[ArrayLike, "shape: (3, 3); rotation matrix"]
