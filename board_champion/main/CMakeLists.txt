set(core "../../native")
set(model_dir "${CMAKE_CURRENT_SOURCE_DIR}/../../results/champion")
if(DEFINED SP_MODEL_DIR)
    set(model_dir "${SP_MODEL_DIR}")
endif()
set(portable "${core}/final_receiver.c"
    "${core}/champion/arithmetic.c" "${core}/champion/dsp.c" "${core}/champion/scoring.c"
    "${core}/champion/policy.c" "${core}/champion/serial.c")
idf_component_register(SRCS "main.c" ${portable}
    INCLUDE_DIRS "." "${core}" "${core}/champion" "${model_dir}"
    REQUIRES esp_wifi esp_timer esp_event esp_driver_uart)
target_compile_options(${COMPONENT_LIB} PRIVATE -fstack-usage -ffp-contract=off -fno-fast-math)
set_source_files_properties(${portable} PROPERTIES COMPILE_OPTIONS "-std=c11;-Werror")
