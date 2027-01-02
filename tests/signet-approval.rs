//! Reproduce the wallet's w2_sitting example with three public test draws.
use refugium_node::node::{Network, Node, Tip};
use refugium_view::create::menu::Band;
use refugium_view::create::menu::path::PathKind;
use refugium_view::create::menu::seeds::Make;
use refugium_view::create::sitting::ExportOutcome;
use refugium_view::create::{CreateModel, RealApi, Role};
use std::path::PathBuf;

fn main() {
    std::thread::Builder::new()
        .stack_size(mr_codec::par::STACK_BYTES)
        .spawn(generate)
        .unwrap()
        .join()
        .unwrap();
}

fn generate() {
    let dir = PathBuf::from(std::env::args_os().nth(1).unwrap());
    assert!(Network::signet().bind_session());
    let mut m = CreateModel::new();
    m.set_now(std::env::args().nth(2).unwrap().parse().unwrap());
    let a = m.people()[0];
    m.set_person_name(a, "Alice");
    let b = m.add_person();
    m.set_person_name(b, "Bob");
    m.tick_role(b, Role::Cosigner, true);
    let c = m.add_person();
    m.set_person_name(c, "Carol");
    m.tick_role(c, Role::Heir, true);
    let vault = m.add_refuge(Band::Vault).unwrap();
    for (people, kind) in [
        (vec![a, b], PathKind::Multisig),
        (vec![c], PathKind::PrimaryHeir),
    ] {
        m.open_picker(vault);
        for id in people {
            m.picker_tick(id, true);
        }
        m.picker_choose(kind);
        m.picker_add().unwrap();
    }
    for s in m.build_seeds() {
        m.set_seed_make(s, Make::Draws);
    }
    m.set_sibling_tick(true);
    m.choose_sitting_folder(dir.clone());
    let idle = Node::new(Network::signet(), dir.join("unused-cookie"));
    let out = m.export_plan(&idle, &RealApi);
    assert!(matches!(out, ExportOutcome::Written(_)), "{out:?}");
    m.approve_offline_sitting(Tip {
        blocks: 200_000,
        mediantime: 1_790_985_400,
    })
    .unwrap();
}
