#!/usr/bin/env python3
"""
Unit and parsing tests for telegram_series_downloader.
Validates episode extraction, deduplication keys, movie title parsing,
and SSID string normalization.
"""

import os
import sys

# Ensure local module is loaded
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from telegram_series_downloader import (
    show_episode_key,
    _norm_ssid,
    normalize_key,
    movie_title,
    clean_title_part
)

def test_episode_key_parsing():
    assert show_episode_key("Rick.and.Morty.S09E07.1080p.10bit.mkv") == ("rickandmorty", 9, 7)
    assert show_episode_key("X-Men.'97.S02E01.1080p.10bit.mkv") == ("xmen97", 2, 1)
    assert show_episode_key("House_of_the_Dragon_S03E02_1080p.mkv") == ("houseofthedragon", 3, 2)
    assert show_episode_key("Widow's Bay S01E10 720p.mkv") == ("widowsbay", 1, 10)
    assert show_episode_key("Masters.of.the.Universe.2026.mkv") is None  # movie, no S/E


def test_ssid_normalization():
    assert _norm_ssid("Office’s_Hotspot") == _norm_ssid("Office's_Hotspot")
    assert _norm_ssid("MOBILE_WIFI_5G") == _norm_ssid("mobile_wifi_5g")


def test_folder_normalization():
    assert normalize_key("House of the Dragon (2022)") == "houseofthedragon2022"
    assert normalize_key("Better Call Saul") == "bettercallsaul"


def test_movie_title_extraction():
    assert movie_title("Project.Hail.Mary.2026.1080p.x265.AAC2.0-ReleaseTag.mkv") == "Project Hail Mary"
    assert movie_title("@Channel_Name.Ninja.Scroll.1993.720p.BluRay.x264.mp4") == "Ninja Scroll"
    assert movie_title("The.Emperors.New.Groove.2000.[@Intermedia™].BluRay.mkv") == "The Emperors New Groove"
    assert movie_title("Apocalypse Now (1979).Final.Cut.720p.UHD.BluRay.x265.mkv") == "Apocalypse Now"
    assert movie_title("Goodfellas.1990.REMASTERED.1080p.BluRay.x265-RARBG.mkv") == "Goodfellas"
    assert movie_title("Predator.Badlands.2025.1080p.10bit.WEBRip.@Uploader.x265.HEVC.mkv") == "Predator Badlands"


def test_clean_title_part():
    assert clean_title_part("House.of.the.Dragon.") == "House of the Dragon"
    assert clean_title_part("X-Men.'97.") == "X-Men '97"
    assert clean_title_part("Widow's.Bay.") == "Widow's Bay"
    # Channel prefix stripping
    assert clean_title_part("@Release_Group.Castlevania.Nocturne") == "Castlevania Nocturne"
    assert clean_title_part("@MediaHub.Some.Show") == "Some Show"
    assert clean_title_part("[@Intermedia™].The.Expanse") == "The Expanse"
    assert clean_title_part("ATM-CHANNEL.The.Witcher") == "The Witcher"
    assert clean_title_part("@MediaGroup.House.of.the.Dragon.") == "House of the Dragon"


def main():
    test_episode_key_parsing()
    test_ssid_normalization()
    test_folder_normalization()
    test_movie_title_extraction()
    test_clean_title_part()
    print("ALL TESTS PASSED: Parsing and deduplication logic verified.")


if __name__ == "__main__":
    main()
