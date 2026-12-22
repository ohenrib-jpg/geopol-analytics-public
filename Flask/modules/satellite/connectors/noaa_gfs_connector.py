"""
NOAA GFS Connector — Télécharge les données vent depuis NOAA GRIB Filter
et les formate en JSON leaflet-velocity.

Source : NOAA NCEP Global Forecast System (GFS) 1° resolution
Endpoint : https://nomads.ncep.noaa.gov/cgi-bin/filter_gfs_1p00.pl
Fréquence : 4 cycles/jour (00, 06, 12, 18 UTC), disponibles ~5h après

Pas de clé API, pas de rate-limit. Données publiques US Government.
Dépendance : eccodes (apt install libeccodes-dev && pip install eccodes)
"""

import logging
import tempfile
import os
from datetime import datetime, timedelta, timezone

import requests

logger = logging.getLogger(__name__)

# Délai moyen avant disponibilité d'un cycle GFS (en heures)
_GFS_DELAY_HOURS = 5
_GFS_CYCLES = [0, 6, 12, 18]

FILTER_URL = "https://nomads.ncep.noaa.gov/cgi-bin/filter_gfs_1p00.pl"


class NOAAGFSConnector:
    """Connecteur NOAA GRIB Filter → JSON leaflet-velocity pour le vent."""

    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'GEOPOL-Analytics/2.0',
            'Accept': 'application/octet-stream',
        })

    @staticmethod
    def _get_latest_cycle():
        """Détermine le dernier cycle GFS probablement disponible."""
        now = datetime.now(timezone.utc)
        available_at = now - timedelta(hours=_GFS_DELAY_HOURS)

        cycle_hour = max(c for c in _GFS_CYCLES if c <= available_at.hour)
        cycle_date = available_at.strftime('%Y%m%d')

        # Si aucun cycle du jour n'est disponible, prendre 18Z de la veille
        if available_at.hour < _GFS_CYCLES[0]:
            yesterday = available_at - timedelta(days=1)
            cycle_date = yesterday.strftime('%Y%m%d')
            cycle_hour = 18

        return cycle_date, cycle_hour

    def _download_grib(self, cycle_date, cycle_hour):
        """Télécharge le fichier GRIB2 filtré (UGRD+VGRD 10m, global 1°)."""
        hh = f"{cycle_hour:02d}"
        params = {
            'dir': f'/gfs.{cycle_date}/{hh}/atmos',
            'file': f'gfs.t{hh}z.pgrb2.1p00.f000',
            'var_UGRD': 'on',
            'var_VGRD': 'on',
            'lev_10_m_above_ground': 'on',
            'subregion': '',
            'toplat': 90,
            'leftlon': 0,
            'rightlon': 360,
            'bottomlat': -90,
        }

        logger.info(f"[NOAA] Downloading GFS {cycle_date}/{hh}z UGRD+VGRD 10m 1°")
        resp = self.session.get(FILTER_URL, params=params, timeout=60)

        if resp.status_code == 404:
            logger.warning(f"[NOAA] GFS {cycle_date}/{hh}z not available (404)")
            return None

        resp.raise_for_status()

        if len(resp.content) < 1000:
            body = resp.content.decode('utf-8', errors='replace')
            if 'does not exist' in body.lower() or '<html' in body.lower():
                logger.warning(f"[NOAA] GFS {cycle_date}/{hh}z returned error page")
                return None

        logger.info(f"[NOAA] Downloaded {len(resp.content)} bytes")
        return resp.content

    @staticmethod
    def _parse_grib_eccodes(grib_bytes):
        """Parse GRIB2 avec eccodes, retourne (u_array, v_array, grid_info)."""
        import eccodes

        u_data = None
        v_data = None
        grid_info = {}

        # Écrire dans un fichier temporaire (eccodes travaille avec des fichiers)
        with tempfile.NamedTemporaryFile(suffix='.grib2', delete=False) as tmp:
            tmp.write(grib_bytes)
            tmp_path = tmp.name

        try:
            with open(tmp_path, 'rb') as f:
                while True:
                    msgid = eccodes.codes_grib_new_from_file(f)
                    if msgid is None:
                        break

                    try:
                        short_name = eccodes.codes_get(msgid, 'shortName')
                        level_type = eccodes.codes_get(msgid, 'typeOfLevel')
                        level = eccodes.codes_get(msgid, 'level')

                        if level_type == 'heightAboveGround' and level == 10:
                            values = eccodes.codes_get_values(msgid)

                            if not grid_info:
                                grid_info = {
                                    'nx': eccodes.codes_get(msgid, 'Ni'),
                                    'ny': eccodes.codes_get(msgid, 'Nj'),
                                    'la1': eccodes.codes_get(msgid, 'latitudeOfFirstGridPointInDegrees'),
                                    'la2': eccodes.codes_get(msgid, 'latitudeOfLastGridPointInDegrees'),
                                    'lo1': eccodes.codes_get(msgid, 'longitudeOfFirstGridPointInDegrees'),
                                    'lo2': eccodes.codes_get(msgid, 'longitudeOfLastGridPointInDegrees'),
                                    'dx': eccodes.codes_get(msgid, 'iDirectionIncrementInDegrees'),
                                    'dy': eccodes.codes_get(msgid, 'jDirectionIncrementInDegrees'),
                                }

                            if short_name == '10u':
                                u_data = [round(v, 2) for v in values]
                                logger.info(f"[NOAA] U-wind: {len(u_data)} values")
                            elif short_name == '10v':
                                v_data = [round(v, 2) for v in values]
                                logger.info(f"[NOAA] V-wind: {len(v_data)} values")

                    finally:
                        eccodes.codes_release(msgid)

                    if u_data and v_data:
                        break

        finally:
            os.unlink(tmp_path)

        return u_data, v_data, grid_info

    @staticmethod
    def _flip_rows_if_needed(data, nx, ny, la1, la2):
        """Inverse les lignes si la grille va du sud au nord (leaflet-velocity attend nord→sud)."""
        if la1 < la2:
            # Données sud→nord, inverser pour obtenir nord→sud
            flipped = []
            for row_idx in range(ny - 1, -1, -1):
                start = row_idx * nx
                flipped.extend(data[start:start + nx])
            return flipped
        return data

    @staticmethod
    def _format_velocity_json(u_data, v_data, grid_info, cycle_date, cycle_hour):
        """Formate en JSON leaflet-velocity (même structure que OpenMeteoConnector)."""
        ref_time = f"{cycle_date[:4]}-{cycle_date[4:6]}-{cycle_date[6:8]}T{cycle_hour:02d}:00:00Z"

        nx = grid_info.get('nx', 360)
        ny = grid_info.get('ny', 181)
        la1 = grid_info.get('la1', 90)
        la2 = grid_info.get('la2', -90)

        # leaflet-velocity attend la1 > la2 (nord→sud) avec scanMode 0
        # Si GRIB retourne sud→nord, inverser les données
        u_data = NOAAGFSConnector._flip_rows_if_needed(u_data, nx, ny, la1, la2)
        v_data = NOAAGFSConnector._flip_rows_if_needed(v_data, nx, ny, la1, la2)
        if la1 < la2:
            la1, la2 = la2, la1

        header_base = {
            'discipline': 0,
            'disciplineName': 'Meteorological products',
            'gribEdition': 2,
            'center': 7,
            'centerName': 'NCEP/NOAA GFS',
            'refTime': ref_time,
            'significanceOfRT': 'Analysis',
            'parameterUnit': 'm.s-1',
            'forecastTime': 0,
            'surface1Type': 103,
            'surface1Value': 10.0,
            'numberPoints': nx * ny,
            'shape': 0,
            'gridDefinitionTemplate': 0,
            'gridDefinitionDescription': 'Latitude_Longitude',
            'gridUnits': 'degrees',
            'resolution': 48,
            'winds': 'true',
            'scanMode': 0,
            'nx': nx,
            'ny': ny,
            'lo1': grid_info.get('lo1', 0),
            'lo2': grid_info.get('lo2', 359),
            'la1': la1,
            'la2': la2,
            'dx': grid_info.get('dx', 1),
            'dy': grid_info.get('dy', 1),
        }

        return [
            {
                'header': {
                    **header_base,
                    'parameterCategory': 2,
                    'parameterNumber': 2,
                    'parameterNumberName': 'U-component_of_wind',
                },
                'data': u_data,
            },
            {
                'header': {
                    **header_base,
                    'parameterCategory': 2,
                    'parameterNumber': 3,
                    'parameterNumberName': 'V-component_of_wind',
                },
                'data': v_data,
            },
        ]

    def get_wind_grid(self):
        """
        Télécharge et parse les données vent GFS.
        Retourne le JSON leaflet-velocity ou None si échec.
        """
        cycle_date, cycle_hour = self._get_latest_cycle()

        # Essayer le cycle courant, puis le précédent si 404
        for attempt, (d, h) in enumerate([
            (cycle_date, cycle_hour),
            self._previous_cycle(cycle_date, cycle_hour),
        ]):
            grib_bytes = self._download_grib(d, h)
            if grib_bytes:
                try:
                    u_data, v_data, grid_info = self._parse_grib_eccodes(grib_bytes)
                    if u_data and v_data:
                        nonzero = sum(1 for v in u_data if v != 0.0)
                        logger.info(
                            f"[NOAA] GFS {d}/{h:02d}z — "
                            f"{len(u_data)} points, {nonzero} non-zéro "
                            f"({grid_info.get('nx')}×{grid_info.get('ny')})"
                        )
                        return self._format_velocity_json(u_data, v_data, grid_info, d, h)
                    else:
                        logger.warning(f"[NOAA] GFS {d}/{h:02d}z — GRIB2 parse incomplete")
                except ImportError:
                    logger.error("[NOAA] eccodes non installé — apt install libeccodes-dev && pip install eccodes")
                    return None
                except Exception as e:
                    logger.error(f"[NOAA] GRIB2 parse error: {e}", exc_info=True)

        logger.warning("[NOAA] Aucun cycle GFS disponible")
        return None

    @staticmethod
    def _previous_cycle(cycle_date, cycle_hour):
        """Retourne le cycle GFS précédent."""
        idx = _GFS_CYCLES.index(cycle_hour)
        if idx > 0:
            return cycle_date, _GFS_CYCLES[idx - 1]
        else:
            yesterday = datetime.strptime(cycle_date, '%Y%m%d') - timedelta(days=1)
            return yesterday.strftime('%Y%m%d'), 18
