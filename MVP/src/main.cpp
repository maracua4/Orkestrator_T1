#include <OpenXLSX.hpp>
#include <nlohmann/json.hpp>
#include <algorithm>
#include <cctype>
#include <chrono>
#include <ctime>
#include <cstdio>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <set>
#include <sstream>
#include <string>
#include <vector>

namespace fs = std::filesystem;
using json = nlohmann::json;

static std::string trim(std::string s) {
    auto notspace = [](unsigned char c) { return !std::isspace(c); };
    s.erase(s.begin(), std::find_if(s.begin(), s.end(), notspace));
    s.erase(std::find_if(s.rbegin(), s.rend(), notspace).base(), s.end());
    return s;
}
static std::string lower(std::string s) {
    std::transform(s.begin(), s.end(), s.begin(), [](unsigned char c) { return (char)std::tolower(c); });
    return s;
}
static std::string cellText(const OpenXLSX::XLCell& cell) {
    try { return trim(cell.value().get<std::string>()); }
    catch (...) {}
    try {
        std::ostringstream o; o << cell.value().get<double>(); return trim(o.str());
    }
    catch (...) {}
    try {
        std::ostringstream o; o << cell.value().get<int64_t>(); return trim(o.str());
    }
    catch (...) {}
    try { return cell.value().get<bool>() ? "true" : "false"; }
    catch (...) {}
    return "";
}
struct SheetData {
    std::vector<std::string> headers;
    std::vector<std::vector<std::string>> rows;
};

static SheetData readFirstSheet(const fs::path& path) {
    OpenXLSX::XLDocument doc;
    doc.open(path.string());
    auto sheetNames = doc.workbook().worksheetNames();
    if (sheetNames.empty()) throw std::runtime_error("No sheets in the workbook");
    auto ws = doc.workbook().worksheet(sheetNames.front());
    SheetData out;
    const auto rowCount = ws.rowCount();
    const auto colCount = ws.columnCount();
    if (rowCount == 0 || colCount == 0) throw std::runtime_error("The first sheet is empty");
    for (uint32_t c = 1; c <= colCount; ++c) out.headers.push_back(cellText(ws.cell(1, c)));
    for (uint32_t r = 2; r <= rowCount; ++r) {
        std::vector<std::string> row;
        bool allEmpty = true;
        for (uint32_t c = 1; c <= colCount; ++c) {
            auto v = cellText(ws.cell(r, c));
            if (!v.empty()) allEmpty = false;
            row.push_back(v);
        }
        if (!allEmpty) out.rows.push_back(std::move(row));
    }
    doc.close();
    return out;
}
static std::string nowIso() {
    auto t = std::chrono::system_clock::to_time_t(std::chrono::system_clock::now());
    std::tm tm{};
#ifdef _WIN32
    localtime_s(&tm, &t);
#else
    localtime_r(&t, &tm);
#endif
    char b[32]; std::strftime(b, sizeof(b), "%Y-%m-%dT%H:%M:%S", &tm); return b;
}
static std::string datePrefix(std::string s) {
    if (s.size() >= 10 && std::isdigit((unsigned char)s[0]) && s[4] == '-' && s[7] == '-') return s.substr(0, 10);
    if (s.size() >= 10 && s[2] == '.' && s[5] == '.') return s.substr(6, 4) + "-" + s.substr(3, 2) + "-" + s.substr(0, 2);
    try {
        double serial = std::stod(s);
        if (serial >= 20000 && serial <= 80000) {
            using namespace std::chrono;
            sys_days epoch = year{ 1899 } / December / 30;
            sys_days day = epoch + days{ static_cast<long long>(serial) };
            year_month_day ymd{ day };
            char b[16];
            std::snprintf(b, sizeof(b), "%04d-%02u-%02u", int(ymd.year()), unsigned(ymd.month()), unsigned(ymd.day()));
            return b;
        }
    }
    catch (...) {}
    return "";
}
static void writeJson(const fs::path& p, const json& j) {
    fs::create_directories(p.parent_path());
    std::ofstream f(p); if (!f) throw std::runtime_error("Failed to write " + p.string());
    f << j.dump(2, ' ', false, json::error_handler_t::replace);
}
static void writeCsv(const fs::path& p, const std::vector<std::string>& headers,
    const std::vector<std::vector<std::string>>& rows) {
    fs::create_directories(p.parent_path());
    std::ofstream f(p);
    f << "\xEF\xBB\xBF";

    auto quote = [](const std::string& s) {
        std::string x = "\"";
        for (char c : s) { if (c == '"') x += "\"\""; else x += c; }
        return x + "\"";
        };
    for (size_t i = 0;i < headers.size();++i) { if (i)f << ";"; f << quote(headers[i]); } f << "\n";
    for (const auto& row : rows) { for (size_t i = 0;i < row.size();++i) { if (i)f << ";";f << quote(row[i]); } f << "\n"; }
}
static std::map<std::string, size_t> headerMap(const std::vector<std::string>& h) {
    std::map<std::string, size_t> m;
    for (size_t i = 0;i < h.size();++i) m[lower(trim(h[i]))] = i;
    return m;
}
static json validateFile(const fs::path& path, const json& spec, const fs::path& outDir) {
    json result;
    result["file"] = path.filename().string();
    result["status"] = "SUCCESS";
    result["errors"] = json::array();
    result["warnings"] = json::array();
    auto data = readFirstSheet(path);
    auto hm = headerMap(data.headers);
    result["rows_read"] = data.rows.size();
    result["columns_read"] = data.headers.size();
    result["checks"] = json::array();

    auto addCheck = [&](std::string name, bool ok, std::string detail, bool fatal = true) {
        result["checks"].push_back({ {"name",name},{"passed",ok},{"detail",detail} });
        if (!ok) {
            if (fatal) { result["errors"].push_back({ {"check",name},{"detail",detail} }); result["status"] = "ERROR"; }
            else result["warnings"].push_back({ {"check",name},{"detail",detail} });
        }
        };

    std::set<std::string> uniqueHeaders;
    bool duplicateHeader = false;
    for (auto h : data.headers) if (!uniqueHeaders.insert(lower(trim(h))).second) duplicateHeader = true;
    addCheck("Header uniqueness", !duplicateHeader, duplicateHeader ? "Duplicate column names exist" : "No duplicates");

    for (auto c : spec.value("required_columns", std::vector<std::string>{})) {
        bool exists = hm.count(lower(c)) > 0;
        addCheck("Column presence: " + c, exists, exists ? "Column found" : "Missing column: " + c);
    }
    for (auto c : spec.value("not_null", std::vector<std::string>{})) {
        if (!hm.count(lower(c))) continue;
        size_t idx = hm[lower(c)], empty = 0;
        for (const auto& row : data.rows) if (idx >= row.size() || trim(row[idx]).empty()) ++empty;
        addCheck("NOT NULL: " + c, empty == 0, "Empty values: " + std::to_string(empty) + " out of " + std::to_string(data.rows.size()));
    }
    for (auto c : spec.value("unique", std::vector<std::string>{})) {
        if (!hm.count(lower(c))) continue;
        size_t idx = hm[lower(c)], duplicates = 0;
        std::set<std::string> seen;
        for (const auto& row : data.rows) {
            std::string v = idx < row.size() ? trim(row[idx]) : "";
            if (v.empty()) continue;
            if (!seen.insert(v).second) ++duplicates;
        }
        addCheck("UNIQUE: " + c, duplicates == 0, "Duplicate values after first occurrence: " + std::to_string(duplicates));
    }
    for (auto c : spec.value("date_columns", std::vector<std::string>{})) {
        if (!hm.count(lower(c))) continue;
        size_t idx = hm[lower(c)], invalid = 0, nonempty = 0;
        for (const auto& row : data.rows) {
            std::string v = idx < row.size() ? trim(row[idx]) : "";
            if (v.empty()) continue;
            ++nonempty;
            if (datePrefix(v).empty()) ++invalid;
        }
        addCheck("Date format: " + c, invalid == 0, "Unrecognized: " + std::to_string(invalid) + " out of " + std::to_string(nonempty), false);
    }
    if (result["status"] != "SUCCESS") return result;

    if (spec.contains("semantic_tables") && spec["semantic_tables"].is_object()) {
        for (auto it = spec["semantic_tables"].begin();it != spec["semantic_tables"].end();++it) {
            std::vector<size_t> indices; std::vector<std::string> headers;
            for (const auto& col : it.value()) if (hm.count(lower(col))) {
                indices.push_back(hm[lower(col)]); headers.push_back(col.get<std::string>());
            }
            if (indices.empty()) {
                result["warnings"].push_back({ {"check","Semantic table " + it.key()},{"detail","None of the configured fields were found"} });
                continue;
            }
            std::vector<std::vector<std::string>> rows;
            for (const auto& src : data.rows) {
                std::vector<std::string> dst;
                for (auto ix : indices) dst.push_back(ix < src.size() ? src[ix] : "");
                rows.push_back(std::move(dst));
            }
            writeCsv(outDir / (path.stem().string() + "__" + it.key() + ".csv"), headers, rows);
        }
    }

    std::string mode = spec.value("load_mode", std::string("full"));
    std::string dateCol = spec.value("incremental_date_column", std::string("actualdate"));
    std::string watermark = "";
    fs::path statePath = outDir / "state.json";
    json state = json::object();
    if (fs::exists(statePath)) { try { std::ifstream sf(statePath); sf >> state; } catch (...) {} }
    std::string stateKey = path.filename().string();
    if (state.contains(stateKey)) watermark = state[stateKey].value("last_success_date", std::string(""));
    std::vector<std::vector<std::string>> loadRows;
    std::string maxDate = "";
    size_t dateIdx = hm.count(lower(dateCol)) ? hm[lower(dateCol)] : static_cast<size_t>(-1);
    for (const auto& row : data.rows) {
        std::string d = (dateIdx < row.size()) ? datePrefix(row[dateIdx]) : "";
        if (!d.empty() && (maxDate.empty() || d > maxDate)) maxDate = d;
        if (mode == "full" || (mode == "incremental" && (watermark.empty() || d > watermark))) loadRows.push_back(row);
    }
    result["load_mode"] = mode;
    result["rows_selected_for_load"] = loadRows.size();
    result["previous_watermark"] = watermark;
    result["candidate_last_date"] = maxDate;

    writeCsv(outDir / (path.stem().string() + "__loaded.csv"), data.headers, loadRows);
    result["output_file"] = path.stem().string() + "__loaded.csv";
    return result;
}

int main(int argc, char** argv) {
    try {
        fs::path configPath = argc > 1 ? argv[1] : "config/pipeline.json";
        fs::path inputRoot = argc > 2 ? argv[2] : "input";
        fs::path outputRoot = argc > 3 ? argv[3] : "output";
        std::string serviceFilter = argc > 4 ? argv[4] : "";

        std::ifstream cf(configPath);
        if (!cf) throw std::runtime_error("Config not found: " + configPath.string());
        json cfg; cf >> cfg;

        fs::create_directories(outputRoot);
        json run = { {"run_id",nowIso()},{"started_at",nowIso()},{"status","SUCCESS"},{"services",json::array()} };

        for (const auto& service : cfg.at("services")) {
            if (!service.value("enabled", true)) continue;
            std::string svcName = service.at("name").get<std::string>();
            std::string svcFolder = service.value("input_folder", std::string("broker"));
            if (!serviceFilter.empty() && lower(serviceFilter) != lower(svcFolder) && lower(serviceFilter) != lower(svcName)) {
                continue;
            }
            json svc = { {"name",svcName},{"folder",svcFolder},{"status","SUCCESS"},{"files",json::array()},
                      {"steps",json::array({
                        {{"name","File loading"},{"status","RUNNING"}},
                        {{"name","Validation"},{"status","QUEUED"}},
                        {{"name","Transformation and splitting"},{"status","QUEUED"}},
                        {{"name","Risk calculation"},{"status","NOT_IN_SCOPE"}}
                      })} };
            fs::path folder = inputRoot / svcFolder;

            for (const auto& fileSpec : service.at("files")) {
                fs::path file = folder / fileSpec.at("name").get<std::string>();
                json fresult;
                try {
                    if (!fs::exists(file)) throw std::runtime_error("File missing: " + file.string());
                    fresult = validateFile(file, fileSpec, outputRoot / svcName);
                }
                catch (const std::exception& e) {
                    fresult = { {"file",file.filename().string()},{"status","FAILED"},{"errors",json::array({{{"check","File reading"},{"detail",e.what()}}})} };
                }
                if (fresult.value("status", std::string("FAILED")) == "FAILED") svc["status"] = "FAILED";
                else if (fresult.value("status", std::string("FAILED")) == "ERROR" && svc["status"] == "SUCCESS") svc["status"] = "ERROR";
                svc["files"].push_back(fresult);
            }

            svc["steps"][0]["status"] = svc["status"] == "FAILED" ? "FAILED" : "SUCCESS";
            svc["steps"][1]["status"] = svc["status"];
            svc["steps"][2]["status"] = svc["status"] == "SUCCESS" ? "SUCCESS" : "BLOCKED";
            run["services"].push_back(svc);

            if (svc["status"] == "FAILED") run["status"] = "FAILED";
            else if (svc["status"] == "ERROR" && run["status"] == "SUCCESS") run["status"] = "ERROR";
        }

        run["finished_at"] = nowIso();
        run["message"] = run["status"] == "SUCCESS" ? "All checks passed." : (run["status"] == "FAILED" ? "Process failed: read/launch error." : "Checks completed with errors: open the list of errors by file.");

        writeJson(outputRoot / "last_run.json", run);

        json state = json::object();
        fs::path statePath = outputRoot / "state.json";
        if (fs::exists(statePath)) { try { std::ifstream sf(statePath); sf >> state; } catch (...) {} }

        if (run["status"] == "SUCCESS") {
            for (const auto& svc : run["services"]) for (const auto& f : svc["files"]) {
                if (f.value("status", std::string("")) == "SUCCESS") {
                    std::string name = f.value("file", std::string(""));
                    std::string last = f.value("candidate_last_date", std::string(""));
                    if (!last.empty()) state[name] = { {"last_success_date",last},{"updated_at",nowIso()} };
                }
            }
        }
        writeJson(statePath, state);

        std::cout << run["status"] << ": " << run["message"] << "\n";
        std::cout << "Report: " << (outputRoot / "last_run.json").string() << "\n";
        return run["status"] == "SUCCESS" ? 0 : 2;
    }
    catch (const std::exception& e) {
        std::cerr << "FATAL: " << e.what() << "\n";
        return 3;
    }
}