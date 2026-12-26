"""Register existing real satellite datasets in the environmental catalog."""

from __future__ import annotations

from app.data_engineering import register_dataset
from app.config import DATA_DIR


def main() -> None:
    datasets = [
        {
            "id": "chirps-kamrup-2026-06",
            "indicator": "rainfall",
            "source": "CHIRPS daily precipitation",
            "path": DATA_DIR / "rainfall" / "chirps_june2026.tif",
            "spatial_resolution_m": 5566.0,
            "temporal_start": "2026-06-01",
            "temporal_end": "2026-06-30",
            "acquisition_date": "2026-09-07",
            "methodology": "Sum of daily precipitation to June monthly total; district zonal mean.",
            "units": "mm per month",
        },
        {
            "id": "jrc-kamrup-historical",
            "indicator": "surface_water",
            "source": "JRC Global Surface Water v1.4",
            "path": DATA_DIR / "water" / "jrc_water.tif",
            "spatial_resolution_m": 30.0,
            "temporal_start": "1984",
            "temporal_end": "2021",
            "acquisition_date": "2026-09-07",
            "methodology": "Occurrence >= 50 percent counts a pixel as water.",
            "units": "occurrence percent; area km2",
        },
        {
            "id": "chirps-assam-2026-06",
            "indicator": "rainfall",
            "source": "CHIRPS daily precipitation",
            "path": DATA_DIR / "rainfall" / "chirps_june2026_assam.tif",
            "spatial_resolution_m": 5566.0,
            "temporal_start": "2026-06-01",
            "temporal_end": "2026-06-30",
            "acquisition_date": "2026-09-07",
            "methodology": "Sum of daily precipitation; district zonal mean.",
            "units": "mm per month",
        },
        {
            "id": "jrc-assam-historical",
            "indicator": "surface_water",
            "source": "JRC Global Surface Water v1.4",
            "path": DATA_DIR / "water" / "jrc_water_assam.tif",
            "spatial_resolution_m": 30.0,
            "temporal_start": "1984",
            "temporal_end": "2021",
            "acquisition_date": "2026-09-07",
            "methodology": "Occurrence >= 50 percent counts a pixel as water.",
            "units": "occurrence percent; area km2",
        },
    ]
    for dataset in datasets:
        dataset_id = dataset.pop("id")
        result = register_dataset(dataset_id=dataset_id, **dataset)
        print(dataset_id, "valid" if result["valid"] else "unavailable/invalid", result["issues"])


if __name__ == "__main__":
    main()
