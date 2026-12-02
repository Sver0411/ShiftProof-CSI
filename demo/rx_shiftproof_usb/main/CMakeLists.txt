get_filename_component(sp_root "${CMAKE_CURRENT_LIST_DIR}/../../.." ABSOLUTE)
set(core "${sp_root}/native")
set(model_dir "${sp_root}/results/extended_care")

set(portable
    "${core}/final_receiver.c"
    "${core}/champion/arithmetic.c"
    "${core}/champion/dsp.c"
    "${core}/champion/scoring.c"
    "${core}/champion/policy.c"
    "${core}/champion/serial.c")

idf_component_register(SRCS "main.c" ${portable}
    INCLUDE_DIRS "." "${core}" "${core}/champion" "${model_dir}"
    REQUIRES esp_wifi esp_timer esp_event nvs_flash)

target_compile_options(${COMPONENT_LIB} PRIVATE -ffp-contract=off -fno-fast-math -Wno-array-parameter)
set_source_files_properties(${portable} PROPERTIES COMPILE_OPTIONS "-std=c11")
