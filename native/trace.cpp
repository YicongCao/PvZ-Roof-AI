// A recorder for unmodified FinBird worlds. All combat and placement is upstream.
#include "world.h"

#include <array>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <vector>

using pvz_emulator::world;
using namespace pvz_emulator::object;
using P = plant_type;
using Writer = rapidjson::Writer<rapidjson::StringBuffer>;
constexpr std::array deck = {P::cherry_bomb, P::flower_pot, P::cabbagepult,
    P::sunflower, P::wallnut, P::squash, P::jalapeno, P::melonpult, P::pumpkin, P::kernelpult};

struct Intent { int t, slot, row, col; };
struct Event {
    int t;
    const char* kind;
    std::vector<int> args;
};

static bool live(zombie& z) {
    return !z.is_dead && z.is_not_dying && !z.has_death_status() && z.hp > 0 && !z.is_hypno;
}

static int count_active(scene& s) {
    int count = 0;
    for (auto& z : s.zombies) count += live(z);
    return count;
}

// A deliberately artificial paired fixture, not a zero-flag training reset.
static int setup(world& w, unsigned seed) {
    w.reset();
    auto& s = w.scene;
    s.rng.seed(seed);
    s.zombie_dancing_clock = s.rng() % 10000;
    s.sun.sun = 150;
    s.spawn.total_flags = 0;
    w.spawn.reset();
    w.sun.reset();
    int first_id = -1;
    for (int r = 0; r < 5; r++) {
        for (int c = 0; c < 3; c++) {
            auto& pot = w.plant_factory.create(P::flower_pot, r, c);
            if (first_id < 0) first_id = pot.uuid;
        }
        for (int c = 0; c < 2; c++) w.plant_factory.create(P::cabbagepult, r, c);
    }
    w.plant_factory.create(P::flower_pot, 2, 6);
    if (!w.select_plants({deck.begin(), deck.end()})) throw std::runtime_error("card selection");
    return first_id; // IDs are process-wide in the upstream library. Rebase per episode.
}

static void ints(Writer& out, std::initializer_list<int> fields) {
    out.StartArray();
    for (int v : fields) out.Int(v);
    out.EndArray();
}

// Avoid world::to_json(), whose scene writer has an extra EndArray in 198b2155.
static void frame(Writer& out, scene& s, int t, int base) {
    out.StartObject();
    out.Key("t"); out.Int(t);
    out.Key("wave"); out.Uint(s.spawn.wave);
    out.Key("sun"); out.Uint(s.sun.sun);
    out.Key("cd"); out.StartArray();
    for (auto& c : s.cards) out.Uint(c.cold_down);
    out.EndArray();
    out.Key("enemies"); out.StartArray();
    for (auto& z : s.zombies) {
        if (!live(z)) continue;
        ints(out, {z.uuid - base, int(z.type), int(z.row), int(std::lround(z.x)), z.hp,
                   int(z.max_hp), int(z.accessory_1.hp), int(z.accessory_2.hp)});
    }
    out.EndArray();
    out.Key("plants"); out.StartArray();
    for (auto& p : s.plants) {
        if (!p.is_dead && p.hp > 0)
            ints(out, {p.uuid - base, int(p.type), int(p.row), int(p.col), p.hp, p.max_hp});
    }
    out.EndArray();
    out.Key("shots"); out.StartArray();
    for (auto& p : s.projectiles) {
        if (p.is_visible && !p.is_disappeared)
            ints(out, {int(p.type), p.row, int(std::lround(p.x))});
    }
    out.EndArray();
    out.EndObject();
}

static Event apply_intent(world& w, const Intent& a) {
    auto& s = w.scene;
    const auto card = deck.at(a.slot);
    world::action_masks mask;
    w.get_available_actions({{int(card), a.row, a.col}}, mask);
    const int sun = s.sun.sun;
    const int cooldown = s.cards[a.slot].cold_down;
    // Also record rejected attempts. The public plant API performs its own validation.
    const bool ok = w.plant(card, a.row, a.col);
    return {a.t, ok ? "plant" : "reject",
            {a.slot, a.row, a.col, mask.at(0), sun - int(s.sun.sun), cooldown}};
}

static void record(unsigned seed, int limit, int stride, const std::vector<Intent>& plan) {
    auto game = std::make_unique<world>(scene_type::roof);
    auto& w = *game;
    auto& s = w.scene;
    const int base = setup(w, seed);
    rapidjson::StringBuffer buf;
    Writer out(buf);
    out.StartObject();
    out.Key("frames"); out.StartArray();
    std::vector<Event> events;
    size_t i = 0;
    int prior_n = 0, prior_wave = 0, tick = 0;
    const char* result = "cutoff";
    for (;; ++tick) {
        const bool ended = tick > 0 && w.update();
        bool terminal = ended || s.is_game_over || tick == limit;
        const size_t before = events.size();
        if (s.is_game_over) result = "lost";
        else if (ended) result = "round_end";
        if (int(s.spawn.wave) != prior_wave && !ended) {
            events.push_back({tick, "wave", {int(s.spawn.wave)}});
            prior_wave = int(s.spawn.wave);
        }
        if (!terminal && i < plan.size() && plan[i].t == tick)
            events.push_back(apply_intent(w, plan[i++]));
        if (stride > 0) {
            const int n = count_active(s);
            if (prior_n - n >= 3) events.push_back({tick, "drop", {prior_n, n}});
            prior_n = n;
            if (tick % stride == 0 || events.size() != before || terminal)
                frame(out, s, tick, base);
        }
        if (terminal) break;
    }
    out.EndArray();
    events.push_back({tick, result, {}});
    out.Key("events"); out.StartArray();
    for (auto& e : events) {
        out.StartObject();
        out.Key("t"); out.Int(e.t);
        out.Key("kind"); out.String(e.kind);
        out.Key("args"); out.StartArray();
        for (int n : e.args) out.Int(n);
        out.EndArray();
        out.EndObject();
    }
    out.EndArray();
    out.Key("ticks"); out.Int(tick);
    out.Key("result"); out.String(result);
    out.Key("ignored"); out.Uint(unsigned(plan.size() - i));
    out.EndObject();
    std::cout << buf.GetString() << '\n';
}

int main() {
    std::ios::sync_with_stdio(false);
    try {
        long long seed;
        while (std::cin >> seed) {
            int limit, stride, count;
            if (!(std::cin >> limit >> stride >> count) || seed < 0 || seed > 4294967295LL ||
                limit < 1 || limit > 12000 || stride < 0 || stride > 100 ||
                count < 0 || count > 1200) throw std::invalid_argument("bad trial header");
            std::vector<Intent> plan;
            for (int i = 0; i < count; ++i) {
                Intent a;
                if (!(std::cin >> a.t >> a.slot >> a.row >> a.col) || a.t < 0 || a.t >= limit ||
                    (!plan.empty() && a.t <= plan.back().t) || a.slot < 0 || a.slot >= int(deck.size()) ||
                    a.row < 0 || a.row >= 5 || a.col < 0 || a.col >= 9)
                    throw std::invalid_argument("invalid action");
                plan.push_back(a);
            }
            record(unsigned(seed), limit, stride, plan);
        }
        if (!std::cin.eof()) throw std::invalid_argument("expected seed");
    } catch (const std::exception& err) {
        std::cerr << err.what() << '\n';
        return 1;
    }
}
