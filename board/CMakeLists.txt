cmake_minimum_required(VERSION 3.16)
set(COMPONENTS main)
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(b_finalist_s3)
# Keep local obj/ELF build storage small. Symbol table, section map and stack
# reports are sufficient for accounting; this does not change target instructions.
idf_build_set_property(COMPILE_OPTIONS "-g0" APPEND)
