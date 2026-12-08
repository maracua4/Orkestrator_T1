cmake_minimum_required(VERSION 3.20)
project(ExcelOrchestratorMVP LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

include(FetchContent)
FetchContent_Declare(
  OpenXLSX
  GIT_REPOSITORY https://github.com/troldal/OpenXLSX.git
  GIT_TAG master
)
FetchContent_MakeAvailable(OpenXLSX)

FetchContent_Declare(
  nlohmann_json
  GIT_REPOSITORY https://github.com/nlohmann/json.git
  GIT_TAG v3.11.3
)
FetchContent_MakeAvailable(nlohmann_json)

add_executable(orchestrator src/main.cpp)
target_link_libraries(orchestrator PRIVATE OpenXLSX::OpenXLSX nlohmann_json::nlohmann_json)
